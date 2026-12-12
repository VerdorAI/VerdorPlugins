import { test, describe, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";

import worker, {
  computeSyncSignature,
  mergeUpstreamItems,
  resetMemorySnapshotForTests,
} from "../src/worker.mjs";

const __dirname = dirname(fileURLToPath(import.meta.url));
const snapshotPath = resolve(__dirname, "../../registry/verdor-market.index.json");
const realSnapshotText = readFileSync(snapshotPath, "utf8");
const realSnapshot = JSON.parse(realSnapshotText);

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

  test("GET /api/v1/catalog 支持分区、类型、风险等级、关键词与分页", async () => {
    const env = { STATIC_SNAPSHOT: realSnapshotText };

    const pluginsResp = await worker.fetch(
      new Request("https://plugins.verdor.dev/api/v1/catalog?section=plugins&limit=3"),
      env
    );
    assert.equal(pluginsResp.status, 200);
    const pluginsPage = await pluginsResp.json();
    assert.equal(pluginsPage.items.length, 3);
    assert.ok(pluginsPage.totalEstimate >= 5);
    assert.equal(pluginsPage.nextCursor, "3");
    assert.ok(pluginsPage.items.every((it) => it.section === "plugins"));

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
