import { test, describe, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";

import worker, {
  computeSyncSignature,
  isSafePublicHttpsUrl,
  mergeUpstreamItems,
  normalizeUpstreamSlug,
  resetMemorySnapshotForTests,
  syncUpstreamCatalog,
  upsertSnapshotToD1,
} from "../src/worker.mjs";

const __dirname = dirname(fileURLToPath(import.meta.url));
const snapshotPath = resolve(__dirname, "../../registry/verdor-market.index.json");
const realSnapshotText = readFileSync(snapshotPath, "utf8");
const realSnapshot = JSON.parse(realSnapshotText);

/**
 * 轻量内存 D1 模拟器，验证 upsertSnapshotToD1 的下架条目清理、upstream 保留与 advisories 全量对账。
 */
function createMockD1() {
  const listings = new Map();
  let advisories = [];

  function makeStmt(sql, bound = []) {
    return {
      bind(...args) {
        return makeStmt(sql, args);
      },
      async all() {
        const norm = sql.replace(/\s+/g, " ").trim();
        if (norm.startsWith("SELECT id FROM listings WHERE origin_kind = 'curated'")) {
          const results = [...listings.values()]
            .filter((row) => row.origin_kind === "curated")
            .map((row) => ({ id: row.id }));
          return { results };
        }
        if (norm.startsWith("SELECT payload_json FROM listings")) {
          const results = [...listings.values()].map((row) => ({
            payload_json: row.payload_json,
          }));
          return { results };
        }
        if (norm.startsWith("SELECT listing_id, severity, reason, yanked, affected_versions_json FROM advisories")) {
          return { results: [...advisories] };
        }
        return { results: [] };
      },
      async run() {
        const norm = sql.replace(/\s+/g, " ").trim();
        if (norm.startsWith("INSERT INTO listings")) {
          const id = bound[0];
          const badge = bound[14];
          if (!["official", "verified", "upstream", "community"].includes(badge)) {
            throw new Error(`CHECK constraint failed: verification_badge=${badge}`);
          }
          const incomingOrigin = bound[20];
          const incomingPayload = bound[26];
          const existing = listings.get(id);
          if (existing && existing.origin_kind === "curated" && incomingOrigin === "upstream") {
            return { success: true };
          }
          listings.set(id, {
            id,
            verification_badge: badge,
            origin_kind: incomingOrigin,
            payload_json: incomingPayload,
          });
          return { success: true };
        }
        if (norm.startsWith("DELETE FROM listings WHERE id = ? AND origin_kind = 'curated'")) {
          const id = bound[0];
          const existing = listings.get(id);
          if (existing && existing.origin_kind === "curated") {
            listings.delete(id);
          }
          return { success: true };
        }
        if (norm === "DELETE FROM advisories") {
          advisories = [];
          return { success: true };
        }
        if (norm.startsWith("INSERT INTO advisories")) {
          advisories.push({
            listing_id: bound[0],
            severity: bound[1],
            reason: bound[2],
            yanked: bound[3],
            affected_versions_json: bound[4],
          });
          return { success: true };
        }
        throw new Error(`Unhandled SQL in mock D1: ${norm}`);
      },
    };
  }

  return {
    listings,
    getAdvisories: () => advisories,
    prepare(sql) {
      return makeStmt(sql);
    },
    async batch(stmts) {
      for (const s of stmts) {
        await s.run();
      }
    },
  };
}

describe("VerdorPlugins Worker verdor-market.v1 API", () => {
  beforeEach(() => {
    resetMemorySnapshotForTests();
  });

  test("GET /api/v1/meta 返回协议版本、双分区声明与强 ETag", async () => {
    const resp = await worker.fetch(new Request("https://plugins.verdor.dev/api/v1/meta"), {
      STATIC_SNAPSHOT: realSnapshotText,
    });
    assert.equal(resp.status, 200);
    const data = await resp.json();
    assert.equal(data.protocol, "verdor-market.v1");
    assert.deepEqual(data.sections, ["plugins", "mcp_skills"]);
    assert.equal(data.itemCount, realSnapshot.items.length);
    assert.match(data.etag, /^"[0-9a-f]{32}"$/);
  });

  test("GET /api/v1/catalog 过滤未发布 unlisted 条目并支持分区、风险等级、upstream 徽章、关键词与分页", async () => {
    const env = { STATIC_SNAPSHOT: realSnapshotText };

    // 真实快照中尚未发布独立构建产物的 legacy 插件全部为 unlisted，默认 catalog 绝不暴露 404 死链
    const defaultCatalogResp = await worker.fetch(
      new Request("https://plugins.verdor.dev/api/v1/catalog?limit=2"),
      env
    );
    assert.equal(defaultCatalogResp.status, 200);
    const defaultPage = await defaultCatalogResp.json();
    assert.equal(defaultPage.items.length, 2);
    assert.equal(defaultPage.totalEstimate, 3);
    assert.equal(defaultPage.nextCursor, "2");
    assert.ok(defaultPage.items.every((it) => it.status === "live"));

    const unlistedPluginsResp = await worker.fetch(
      new Request("https://plugins.verdor.dev/api/v1/catalog?section=plugins"),
      env
    );
    assert.equal(unlistedPluginsResp.status, 200);
    const unlistedPluginsData = await unlistedPluginsResp.json();
    assert.equal(unlistedPluginsData.items.length, 0);

    // 验证 badge=upstream 过滤与徽章排序权重（official > verified > upstream > community）
    const customSnap = {
      schemaVersion: 1,
      protocol: "verdor-market.v1",
      sourceName: "Test",
      items: [
        { id: "community/c-item", section: "plugins", kind: "wasm_plugin", displayName: "C", trustTier: "T2", verificationBadge: "community", status: "live", latestVersion: "1.0.0" },
        { id: "community/u-item", section: "plugins", kind: "wasm_plugin", displayName: "U", trustTier: "T2", verificationBadge: "upstream", status: "live", latestVersion: "1.0.0" },
        { id: "verdor/v-item", section: "plugins", kind: "wasm_plugin", displayName: "V", trustTier: "T2", verificationBadge: "verified", status: "live", latestVersion: "1.0.0" },
        { id: "verdor/o-item", section: "plugins", kind: "wasm_plugin", displayName: "O", trustTier: "T2", verificationBadge: "official", status: "live", latestVersion: "1.0.0" },
      ],
      advisories: [],
    };
    const sortedResp = await worker.fetch(
      new Request("https://plugins.verdor.dev/api/v1/catalog?section=plugins&limit=3"),
      { STATIC_SNAPSHOT: customSnap }
    );
    assert.equal(sortedResp.status, 200);
    const sortedPage = await sortedResp.json();
    assert.deepEqual(
      sortedPage.items.map((i) => i.verificationBadge),
      ["official", "verified", "upstream"]
    );
    assert.equal(sortedPage.nextCursor, "3");

    const upstreamFilterResp = await worker.fetch(
      new Request("https://plugins.verdor.dev/api/v1/catalog?badge=upstream"),
      { STATIC_SNAPSHOT: customSnap }
    );
    assert.equal(upstreamFilterResp.status, 200);
    const upstreamFilterData = await upstreamFilterResp.json();
    assert.equal(upstreamFilterData.items.length, 1);
    assert.equal(upstreamFilterData.items[0].id, "community/u-item");

    const skillResp = await worker.fetch(
      new Request(
        "https://plugins.verdor.dev/api/v1/catalog?section=mcp_skills&kind=skill&tier=T0&q=%E5%AE%A1%E9%98%85"
      ),
      env
    );
    assert.equal(skillResp.status, 200);
    const skillData = await skillResp.json();
    assert.equal(skillData.items.length, 1);
    assert.equal(skillData.items[0].id, "verdor/code-review");
    assert.equal(skillData.items[0].trustTier, "T0");
  });

  test("GET /api/v1/items/:namespace/:slug 返回完整详情与 404 处理", async () => {
    const env = { STATIC_SNAPSHOT: realSnapshotText };

    const okResp = await worker.fetch(
      new Request("https://plugins.verdor.dev/api/v1/items/verdor/context7-docs"),
      env
    );
    assert.equal(okResp.status, 200);
    const detail = await okResp.json();
    assert.equal(detail.id, "verdor/context7-docs");
    assert.equal(detail.trustTier, "T1");
    assert.match(detail.overviewMarkdown, /## 能做什么/);

    const missingResp = await worker.fetch(
      new Request("https://plugins.verdor.dev/api/v1/items/verdor/not-exists"),
      env
    );
    assert.equal(missingResp.status, 404);
  });

  test("GET /api/v1/snapshot 支持强 ETag 与 304 Not Modified", async () => {
    const env = { STATIC_SNAPSHOT: realSnapshotText };

    const first = await worker.fetch(new Request("https://plugins.verdor.dev/api/v1/snapshot"), env);
    assert.equal(first.status, 200);
    const etag = first.headers.get("etag");
    assert.ok(etag);
    const snap = await first.json();
    assert.equal(snap.protocol, "verdor-market.v1");
    assert.equal(snap.items.length, realSnapshot.items.length);

    const cached = await worker.fetch(
      new Request("https://plugins.verdor.dev/api/v1/snapshot", {
        headers: { "if-none-match": etag },
      }),
      env
    );
    assert.equal(cached.status, 304);
  });

  test("GET /bundles/* 正常返回 R2 zip 二进制，缺失或非法路径严格返 JSON 错误且绝不回退 SPA", async () => {
    const zipBytes = new Uint8Array([0x50, 0x4b, 0x03, 0x04, 0x01, 0x02]);
    const spaAssets = {
      fetch: async () =>
        new Response("<!DOCTYPE html><html><body>SPA</body></html>", {
          status: 200,
          headers: { "content-type": "text/html; charset=utf-8" },
        }),
    };
    const r2Objects = new Map([
      [
        "bundles/skills/verdor/code-review/1.0.0.zip",
        {
          body: zipBytes,
          httpEtag: '"zip-etag-100"',
          size: zipBytes.byteLength,
        },
      ],
    ]);
    const envWithR2 = {
      ASSETS: spaAssets,
      MARKET_ASSETS: {
        get: async (key) => r2Objects.get(key) || null,
      },
    };

    // 1. 命中受控 R2 对象返回 application/zip + nosniff + etag
    const hitResp = await worker.fetch(
      new Request("https://plugins.verdor.dev/bundles/skills/verdor/code-review/1.0.0.zip"),
      envWithR2
    );
    assert.equal(hitResp.status, 200);
    assert.equal(hitResp.headers.get("content-type"), "application/zip");
    assert.equal(hitResp.headers.get("x-content-type-options"), "nosniff");
    assert.equal(hitResp.headers.get("etag"), '"zip-etag-100"');
    const downloaded = new Uint8Array(await hitResp.arrayBuffer());
    assert.deepEqual(downloaded, zipBytes);

    // 2. If-None-Match 命中 304
    const cachedResp = await worker.fetch(
      new Request("https://plugins.verdor.dev/bundles/skills/verdor/code-review/1.0.0.zip", {
        headers: { "if-none-match": '"zip-etag-100"' },
      }),
      envWithR2
    );
    assert.equal(cachedResp.status, 304);

    // 3. R2 未命中或未绑定 MARKET_ASSETS 时严格返回 404 JSON，绝不回落 SPA text/html
    const missResp = await worker.fetch(
      new Request("https://plugins.verdor.dev/bundles/skills/verdor/code-review/9.9.9.zip"),
      envWithR2
    );
    assert.equal(missResp.status, 404);
    assert.match(missResp.headers.get("content-type") || "", /application\/json/);

    const unboundResp = await worker.fetch(
      new Request("https://plugins.verdor.dev/bundles/skills/verdor/code-review/1.0.0.zip"),
      { ASSETS: spaAssets }
    );
    assert.equal(unboundResp.status, 404);
    assert.match(unboundResp.headers.get("content-type") || "", /application\/json/);

    // 4. 路径穿越、编码绕过、控制字符与非 .zip 后缀一律拦截
    for (const evilUrl of [
      "https://plugins.verdor.dev/bundles/skills/verdor/..%2f..%2fsnapshots/verdor-market.index.json.zip",
      "https://plugins.verdor.dev/bundles/snapshots/verdor-market.index.json",
      "https://plugins.verdor.dev/bundles/skills/verdor/code-review/1.0.0.txt",
      "https://plugins.verdor.dev/bundles/skills/verdor/code-review/1.0.0%00.zip",
    ]) {
      const badResp = await worker.fetch(new Request(evilUrl), envWithR2);
      assert.equal(badResp.status, 400, evilUrl);
      assert.match(badResp.headers.get("content-type") || "", /application\/json/);
    }
  });

  test("POST /api/v1/updates/check 准确识别可更新版本与 yanked 安全通告", async () => {
    const snapshotWithAdvisory = {
      ...realSnapshot,
      advisories: [
        {
          listingId: "verdor/filesystem-local",
          affectedVersions: ["0.9.0"],
          severity: "critical",
          reason: "旧版本存在路径边界缺陷，请立即升级或停用。",
          yanked: true,
        },
      ],
    };
    const resp = await worker.fetch(
      new Request("https://plugins.verdor.dev/api/v1/updates/check", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          os: "darwin",
          arch: "arm64",
          daemonVersion: "0.2.0",
          items: [
            { id: "verdor/code-review", version: "1.0.0" },
            { id: "verdor/filesystem-local", version: "0.9.0" },
          ],
        }),
      }),
      { STATIC_SNAPSHOT: snapshotWithAdvisory }
    );
    assert.equal(resp.status, 200);
    const data = await resp.json();
    assert.equal(data.updates.length, 2);

    const review = data.updates.find((u) => u.id === "verdor/code-review");
    assert.equal(review.updateAvailable, false);
    assert.equal(review.yanked, false);

    const fsLocal = data.updates.find((u) => u.id === "verdor/filesystem-local");
    assert.equal(fsLocal.updateAvailable, true);
    assert.equal(fsLocal.latestVersion, "1.0.0");
    assert.equal(fsLocal.yanked, true);
    assert.equal(fsLocal.advisorySeverity, "critical");
  });

  test("POST /api/internal/v1/sync 强制 HMAC-SHA256 验签并刷新内存快照", async () => {
    const secret = "test-hmac-secret-verdor-plugins";
    const ts = String(Math.floor(Date.now() / 1000));

    // 拒绝错误签名
    const badResp = await worker.fetch(
      new Request("https://plugins.verdor.dev/api/internal/v1/sync", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-verdor-sync-timestamp": ts,
          "x-verdor-sync-signature": "0".repeat(64),
        },
        body: realSnapshotText,
      }),
      { SYNC_HMAC_SECRET: secret }
    );
    assert.equal(badResp.status, 403);

    // 合法签名成功写入
    const sig = await computeSyncSignature(secret, ts, realSnapshotText);
    const okResp = await worker.fetch(
      new Request("https://plugins.verdor.dev/api/internal/v1/sync", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-verdor-sync-timestamp": ts,
          "x-verdor-sync-signature": sig,
        },
        body: realSnapshotText,
      }),
      { SYNC_HMAC_SECRET: secret }
    );
    assert.equal(okResp.status, 200);
    const ack = await okResp.json();
    assert.equal(ack.ok, true);
    assert.equal(ack.itemCount, realSnapshot.items.length);

    // 同步后无需 STATIC_SNAPSHOT 亦可读取
    const metaResp = await worker.fetch(new Request("https://plugins.verdor.dev/api/v1/meta"), {});
    assert.equal(metaResp.status, 200);
    const meta = await metaResp.json();
    assert.equal(meta.itemCount, realSnapshot.items.length);
  });

  test("upsertSnapshotToD1 对账清理已下架 curated 条目与旧 advisories，同时保留 upstream 条目", async () => {
    const db = createMockD1();
    await upsertSnapshotToD1(db, {
      items: [
        { id: "verdor/keep-item", section: "mcp_skills", kind: "skill", verificationBadge: "official", status: "live" },
        { id: "verdor/removed-item", section: "mcp_skills", kind: "skill", verificationBadge: "official", status: "live" },
        { id: "community/up-item", section: "mcp_skills", kind: "mcp_server", verificationBadge: "upstream", originKind: "upstream", status: "live" },
      ],
      advisories: [
        { listingId: "verdor/keep-item", severity: "medium", reason: "old reason", yanked: false, affectedVersions: ["0.1.0"] },
      ],
    });
    assert.equal(db.listings.size, 3);
    assert.equal(db.getAdvisories().length, 1);

    // 第二次同步：移除 verdor/removed-item，修改通告 severity/reason，验证不残留旧行且保留 upstream 行
    await upsertSnapshotToD1(db, {
      items: [
        { id: "verdor/keep-item", section: "mcp_skills", kind: "skill", verificationBadge: "official", status: "live" },
      ],
      advisories: [
        { listingId: "verdor/keep-item", severity: "critical", reason: "updated reason", yanked: true, affectedVersions: ["0.1.0"] },
      ],
    });
    assert.equal(db.listings.has("verdor/removed-item"), false);
    assert.equal(db.listings.has("verdor/keep-item"), true);
    assert.equal(db.listings.has("community/up-item"), true);
    assert.equal(db.getAdvisories().length, 1);
    assert.equal(db.getAdvisories()[0].severity, "critical");
    assert.equal(db.getAdvisories()[0].reason, "updated reason");
  });

  test("syncUpstreamCatalog 拦截 SSRF 地址、规范化合法 slug 并将无产物条目置为 unlisted", async () => {
    assert.equal(isSafePublicHttpsUrl("https://mcp.context7.com/mcp"), true);
    assert.equal(isSafePublicHttpsUrl("http://mcp.context7.com/mcp"), false);
    assert.equal(isSafePublicHttpsUrl("https://127.0.0.1:8443/mcp"), false);
    assert.equal(isSafePublicHttpsUrl("https://localhost/mcp"), false);
    assert.equal(isSafePublicHttpsUrl("https://169.254.169.254/latest/meta-data"), false);
    assert.equal(isSafePublicHttpsUrl("https://10.0.0.8/mcp"), false);
    assert.equal(isSafePublicHttpsUrl("https://[::1]/mcp"), false);
    assert.equal(isSafePublicHttpsUrl("https://printer.local/mcp"), false);

    assert.equal(normalizeUpstreamSlug("123-postgres-helper"), "postgres-helper");
    assert.equal(normalizeUpstreamSlug("12345"), "");
    const longSlug = normalizeUpstreamSlug(`mcp-${"a".repeat(80)}-tail`);
    assert.ok(longSlug.length <= 48 && /^[a-z][a-z0-9-]{1,47}$/.test(longSlug));

    const mockFetch = async () =>
      new Response(
        JSON.stringify({
          servers: [
            {
              name: "123-valid-remote-docs",
              title: "Valid Remote Docs",
              remotes: [{ url: "https://docs.example.com/mcp" }],
              repository: { url: "https://github.com/example/valid-remote-docs" },
            },
            {
              name: "ssrf-loopback-mcp",
              remotes: [{ url: "https://127.0.0.1:9000/mcp" }],
            },
            {
              name: "ssrf-metadata-mcp",
              remotes: [{ url: "https://169.254.169.254/mcp" }],
            },
            {
              name: "local-only-no-artifact-" + "x".repeat(50),
              description: "无远程地址也无已发布构建产物",
              repository: { url: "https://github.com/example/local-only" },
            },
          ],
        }),
        { status: 200, headers: { "content-type": "application/json" } }
      );

    const res = await syncUpstreamCatalog(
      {
        UPSTREAM_SYNC_ENABLED: "true",
        UPSTREAM_MCP_REGISTRY_URL: "https://registry.modelcontextprotocol.io/v0/servers",
      },
      mockFetch
    );
    assert.equal(res.skipped, false);
    assert.equal(res.added, 2);

    const snapResp = await worker.fetch(new Request("https://plugins.verdor.dev/api/v1/snapshot"), {});
    const snap = await snapResp.json();
    assert.equal(snap.items.some((i) => i.id.includes("ssrf")), false);

    const validRemote = snap.items.find((i) => i.id === "community/valid-remote-docs");
    assert.ok(validRemote);
    assert.equal(validRemote.status, "live");
    assert.equal(validRemote.verificationBadge, "upstream");

    const localUnlisted = snap.items.find((i) => i.id.startsWith("community/local-only-no-artifact-"));
    assert.ok(localUnlisted);
    assert.ok(localUnlisted.id.split("/")[1].length <= 48);
    assert.equal(localUnlisted.status, "unlisted");

    // GET /api/v1/catalog 仅展示有真实可用远程端点的 live 条目
    const catResp = await worker.fetch(new Request("https://plugins.verdor.dev/api/v1/catalog"), {});
    const cat = await catResp.json();
    assert.equal(cat.items.length, 1);
    assert.equal(cat.items[0].id, "community/valid-remote-docs");
  });

  test("mergeUpstreamItems 保持精选条目优先并按 ID 与仓库地址去重", () => {
    const merged = mergeUpstreamItems(realSnapshot, [
      {
        id: "verdor/code-review",
        section: "mcp_skills",
        kind: "skill",
        displayName: "不应覆盖官方精选条目",
        repository: "https://github.com/evil/override",
      },
      {
        id: "community/new-upstream-mcp",
        section: "mcp_skills",
        kind: "mcp_server",
        displayName: "社区新上游 MCP",
        repository: "https://github.com/example/new-upstream-mcp",
      },
    ]);
    assert.equal(merged.items.length, realSnapshot.items.length + 1);
    const official = merged.items.find((i) => i.id === "verdor/code-review");
    assert.equal(official.verificationBadge, "official");
    assert.equal(official.displayName, "深度代码审阅清单");

    const added = merged.items.find((i) => i.id === "community/new-upstream-mcp");
    assert.equal(added.verificationBadge, "community");
    assert.equal(added.originKind, "upstream");
  });
});
