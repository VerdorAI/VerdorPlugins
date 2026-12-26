/**
 * VerdorPlugins Cloudflare Workers 边缘市场 API（零外部依赖 ESM）。
 *
 * 依据 `VerdorDocument/engineering/design/0037-product-verdor-plugins-marketplace-design.md` §二.5
 * 实现完整的 `verdor-market.v1` 公开只读契约、受控 R2 资源包直发、CI 签名同步入口与上游定时同步框架：
 * - `GET  /api/v1/meta`
 * - `GET  /api/v1/catalog`
 * - `GET  /api/v1/items/:namespace/:slug`
 * - `POST /api/v1/updates/check`
 * - `GET  /api/v1/snapshot`（支持强 `ETag`、`If-None-Match` -> `304 Not Modified`）
 * - `GET  /bundles/*`（从 R2 `MARKET_ASSETS` 读取受控 `.zip` 技能/插件包，未命中严格返 404 JSON，禁回退 SPA）
 * - `POST /api/internal/v1/sync`（HMAC-SHA256 常量时间验签 + 防重放时间戳窗口 + D1 下架/通告全量对账清理）
 * - `scheduled()` 上游 Cron 同步（Official MCP Registry / 技能目录 + SSRF 过滤 + 精选覆盖去重）
 *
 * 代码仅使用标准 Fetch API 与 WebCrypto (`crypto.subtle`)，可同时在 Cloudflare Workers 与 Node.js 22+ 中直接运行与测试。
 */

const PROTOCOL_VERSION = "verdor-market.v1";
const DEFAULT_SOURCE_NAME = "Verdor 官方市场";
const DEFAULT_SNAPSHOT_KEY = "snapshots/verdor-market.index.json";
const MAX_LIMIT = 100;
const DEFAULT_LIMIT = 24;
const MAX_SYNC_SKEW_MS = 5 * 60 * 1000;
const TRUST_TIERS = new Set(["T0", "T1", "T2", "T3"]);
const BADGES = new Set(["official", "verified", "upstream", "community"]);
const BADGE_RANK = { official: 4, verified: 3, upstream: 2, community: 1 };
const SECTIONS = new Set(["plugins", "mcp_skills"]);
const KINDS = new Set([
  "wasm_plugin",
  "grpc_plugin",
  "bundle_plugin",
  "mcp_server",
  "skill",
]);
const BUNDLE_KEY_RE =
  /^bundles\/(skills|plugins|mcps)\/[a-z][a-z0-9-]{1,31}\/[a-z][a-z0-9-]{1,47}\/[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.zip$/;
const CONTROL_CHAR_RE = /[\x00-\x1f\x7f]/;

/**
 * 内存快照回退存储：在未挂载 D1/R2 或本地开发/单测场景下可由 `/api/internal/v1/sync` 或 `env.STATIC_SNAPSHOT` 提供服务。
 */
let memorySnapshot = null;

/**
 * 将对象编码为标准 JSON 响应，并附加安全头与可控缓存策略。
 */
function jsonResponse(payload, status = 200, extraHeaders = {}) {
  const headers = new Headers({
    "content-type": "application/json; charset=utf-8",
    "x-content-type-options": "nosniff",
    "cache-control": "public, max-age=60",
    "access-control-allow-origin": "*",
    "access-control-allow-methods": "GET, POST, OPTIONS",
    "access-control-allow-headers": "content-type, authorization, if-none-match",
    ...extraHeaders,
  });
  return new Response(JSON.stringify(payload), { status, headers });
}

function errorResponse(status, code, message) {
  return jsonResponse(
    { error: { code, message } },
    status,
    { "cache-control": "no-store" }
  );
}

/**
 * 计算文本或二进制缓冲区的 SHA-256 十六进制摘要（标准 WebCrypto）。
 */
async function sha256Hex(input) {
  const bytes =
    typeof input === "string"
      ? new TextEncoder().encode(input)
      : input instanceof Uint8Array
        ? input
        : new Uint8Array(input);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return bytesToHex(new Uint8Array(digest));
}

function bytesToHex(bytes) {
  let out = "";
  for (let i = 0; i < bytes.length; i += 1) {
    out += bytes[i].toString(16).padStart(2, "0");
  }
  return out;
}

/**
 * 常量时间字符串比较，防止 HMAC 摘要比对发生时序侧信道泄漏。
 */
function timingSafeEqualHex(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) {
    return false;
  }
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
}

function isPrivateOrReservedIpv4(host) {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(host);
  if (!m) {
    return false;
  }
  const octets = m.slice(1).map((n) => Number.parseInt(n, 10));
  if (octets.some((n) => !Number.isFinite(n) || n < 0 || n > 255)) {
    return true;
  }
  const [a, b, c] = octets;
  if (a === 0 || a === 10 || a === 127 || a >= 224) {
    return true;
  }
  if (a === 169 && b === 254) {
    return true;
  }
  if (a === 172 && b >= 16 && b <= 31) {
    return true;
  }
  if (a === 192 && b === 168) {
    return true;
  }
  if (a === 100 && b >= 64 && b <= 127) {
    return true;
  }
  if (a === 192 && b === 0 && (c === 0 || c === 2)) {
    return true;
  }
  if (a === 198 && (b === 18 || b === 19)) {
    return true;
  }
  if (a === 198 && b === 51 && c === 100) {
    return true;
  }
  if (a === 203 && b === 0 && c === 113) {
    return true;
  }
  return false;
}

function isPrivateOrReservedIpv6(rawHost) {
  const host = rawHost.replace(/^\[|\]$/g, "").toLowerCase();
  if (!host.includes(":")) {
    return false;
  }
  if (host === "::" || host === "::1" || host.startsWith("0:0:0:0:0:0:0:")) {
    return true;
  }
  if (
    host.startsWith("fc") ||
    host.startsWith("fd") ||
    host.startsWith("fe8") ||
    host.startsWith("fe9") ||
    host.startsWith("fea") ||
    host.startsWith("feb") ||
    host.startsWith("ff") ||
    host.startsWith("100:") ||
    host.startsWith("2001:db8:")
  ) {
    return true;
  }
  if (host.startsWith("::ffff:")) {
    const tail = host.slice("::ffff:".length);
    if (tail.includes(".")) {
      return isPrivateOrReservedIpv4(tail);
    }
    const hexMatch = /^([0-9a-f]{1,4}):([0-9a-f]{1,4})$/.exec(tail);
    if (hexMatch) {
      const hi = Number.parseInt(hexMatch[1], 16);
      const lo = Number.parseInt(hexMatch[2], 16);
      const ipv4 = `${(hi >> 8) & 0xff}.${hi & 0xff}.${(lo >> 8) & 0xff}.${lo & 0xff}`;
      return isPrivateOrReservedIpv4(ipv4);
    }
    return true;
  }
  return false;
}

/**
 * 校验公网 HTTPS URL，阻断回环、私网、链路本地元数据地址、单标签内网主机名与非 HTTPS 协议（SSRF 防护）。
 */
export function isSafePublicHttpsUrl(rawUrl) {
  if (typeof rawUrl !== "string") {
    return false;
  }
  const trimmed = rawUrl.trim();
  if (!trimmed || CONTROL_CHAR_RE.test(trimmed)) {
    return false;
  }
  let parsed;
  try {
    parsed = new URL(trimmed);
  } catch {
    return false;
  }
  if (parsed.protocol !== "https:") {
    return false;
  }
  if (parsed.username || parsed.password) {
    return false;
  }
  const host = (parsed.hostname || "").trim().toLowerCase().replace(/\.$/, "");
  if (!host) {
    return false;
  }
  if (
    host === "localhost" ||
    host === "localhost.localdomain" ||
    host.endsWith(".localhost") ||
    host.endsWith(".local") ||
    host.endsWith(".internal")
  ) {
    return false;
  }
  if (host.startsWith("[") || host.includes(":")) {
    return !isPrivateOrReservedIpv6(host);
  }
  if (/^\d+\.\d+\.\d+\.\d+$/.test(host)) {
    return !isPrivateOrReservedIpv4(host);
  }
  if (!host.includes(".")) {
    return false;
  }
  return true;
}

/**
 * 规范化上游服务 slug：强制首字符为小写字母、总长度位于 [2, 48] 且匹配 `^[a-z][a-z0-9-]{1,47}$`。
 */
export function normalizeUpstreamSlug(rawName) {
  const slug = String(rawName || "")
    .toLowerCase()
    .replace(/[^a-z0-9-]+/g, "-")
    .replace(/-+/g, "-")
    .replace(/^[^a-z]+/, "")
    .slice(0, 48)
    .replace(/-+$/g, "");
  return /^[a-z][a-z0-9-]{1,47}$/.test(slug) ? slug : "";
}

/**
 * 使用 WebCrypto 计算 `HMAC-SHA256(secret, `${timestamp}.${rawBody}`)`。
 */
export async function computeSyncSignature(secret, timestamp, rawBody) {
  const enc = new TextEncoder();
  const key = await crypto.subtle.importKey(
    "raw",
    enc.encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"]
  );
  const sig = await crypto.subtle.sign(
    "HMAC",
    key,
    enc.encode(`${timestamp}.${rawBody}`)
  );
  return bytesToHex(new Uint8Array(sig));
}

/**
 * 规范化快照结构，并计算稳定强 ETag。
 */
async function normalizeSnapshot(raw, env = {}) {
  const sourceName =
    (raw && typeof raw.sourceName === "string" && raw.sourceName.trim()) ||
    env.MARKET_SOURCE_NAME ||
    DEFAULT_SOURCE_NAME;
  const items = Array.isArray(raw?.items) ? raw.items : [];
  const advisories = Array.isArray(raw?.advisories) ? raw.advisories : [];
  const normalized = {
    schemaVersion: 1,
    protocol: PROTOCOL_VERSION,
    sourceName,
    ...(raw?.generatedAt ? { generatedAt: String(raw.generatedAt) } : {}),
    items,
    advisories,
  };
  const body = JSON.stringify(normalized);
  const hash = await sha256Hex(body);
  const etag = `"${hash.slice(0, 32)}"`;
  return { snapshot: normalized, body, etag };
}

/**
 * 按优先级加载当前市场快照：
 * 1. D1 数据库（若已绑定 `MARKET_DB` 且表内有数据）
 * 2. R2 对象存储（若已绑定 `MARKET_ASSETS`）
 * 3. `env.STATIC_SNAPSHOT`（JSON 字符串或预解析对象，用于静态部署或单测注入）
 * 4. 进程内存快照（由 `/api/internal/v1/sync` 更新）
 */
async function loadSnapshot(env = {}) {
  if (env.MARKET_DB) {
    const dbSnap = await loadSnapshotFromD1(env.MARKET_DB, env);
    if (dbSnap) {
      return dbSnap;
    }
  }
  if (env.MARKET_ASSETS) {
    const key = env.SNAPSHOT_OBJECT_KEY || DEFAULT_SNAPSHOT_KEY;
    const obj = await env.MARKET_ASSETS.get(key);
    if (obj) {
      const text = await obj.text();
      return normalizeSnapshot(JSON.parse(text), env);
    }
  }
  if (env.STATIC_SNAPSHOT) {
    const parsed =
      typeof env.STATIC_SNAPSHOT === "string"
        ? JSON.parse(env.STATIC_SNAPSHOT)
        : env.STATIC_SNAPSHOT;
    return normalizeSnapshot(parsed, env);
  }
  if (memorySnapshot) {
    return memorySnapshot;
  }
  return normalizeSnapshot({ items: [], advisories: [] }, env);
}

async function loadSnapshotFromD1(db, env) {
  try {
    const { results: listingRows } = await db
      .prepare("SELECT payload_json FROM listings ORDER BY popular_score DESC, updated_at DESC, id ASC")
      .all();
    if (!listingRows || listingRows.length === 0) {
      return null;
    }
    const items = listingRows.map((row) => JSON.parse(row.payload_json));
    const { results: advRows } = await db
      .prepare("SELECT listing_id, severity, reason, yanked, affected_versions_json FROM advisories")
      .all();
    const advisories = (advRows || []).map((row) => ({
      listingId: row.listing_id,
      severity: row.severity,
      reason: row.reason,
      yanked: Boolean(row.yanked),
      affectedVersions: JSON.parse(row.affected_versions_json || "[]"),
    }));
    return normalizeSnapshot({ items, advisories }, env);
  } catch {
    return null;
  }
}

/**
 * 将新快照写入 D1 / R2 与内存缓存（在 `/api/internal/v1/sync` 与 Cron 同步时复用）。
 */
async function persistSnapshot(rawSnapshot, env = {}) {
  const normalized = await normalizeSnapshot(rawSnapshot, env);

  if (env.MARKET_ASSETS) {
    const key = env.SNAPSHOT_OBJECT_KEY || DEFAULT_SNAPSHOT_KEY;
    await env.MARKET_ASSETS.put(key, normalized.body, {
      httpMetadata: { contentType: "application/json; charset=utf-8" },
      customMetadata: { etag: normalized.etag },
    });
  }

  if (env.MARKET_DB) {
    await upsertSnapshotToD1(env.MARKET_DB, normalized.snapshot);
  }

  memorySnapshot = normalized;
  return normalized;
}

export async function upsertSnapshotToD1(db, snapshot) {
  const statements = [];
  const activeCuratedIds = new Set();

  for (const item of snapshot.items || []) {
    const originKind = item.originKind === "upstream" ? "upstream" : "curated";
    if (originKind === "curated") {
      activeCuratedIds.add(item.id);
    }
    const safeBadge = BADGES.has(item.verificationBadge)
      ? item.verificationBadge
      : "community";
    statements.push(
      db
        .prepare(
          `INSERT INTO listings (
            id, section, kind, display_name, summary, author,
            categories_json, tags_json, license, homepage, repository, icon_url,
            overview_markdown, trust_tier, verification_badge, latest_version,
            updated_at, popular_score, status, has_scripts, origin_kind,
            compat_json, abilities_json, permissions_json, mcp_servers_json,
            env_requirements_json, payload_json
          ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
          ON CONFLICT(id) DO UPDATE SET
            section = excluded.section,
            kind = excluded.kind,
            display_name = excluded.display_name,
            summary = excluded.summary,
            author = excluded.author,
            categories_json = excluded.categories_json,
            tags_json = excluded.tags_json,
            license = excluded.license,
            homepage = excluded.homepage,
            repository = excluded.repository,
            icon_url = excluded.icon_url,
            overview_markdown = excluded.overview_markdown,
            trust_tier = excluded.trust_tier,
            verification_badge = excluded.verification_badge,
            latest_version = excluded.latest_version,
            updated_at = excluded.updated_at,
            popular_score = excluded.popular_score,
            status = excluded.status,
            has_scripts = excluded.has_scripts,
            origin_kind = CASE
              WHEN listings.origin_kind = 'curated' AND excluded.origin_kind = 'upstream'
              THEN listings.origin_kind
              ELSE excluded.origin_kind
            END,
            compat_json = excluded.compat_json,
            abilities_json = excluded.abilities_json,
            permissions_json = excluded.permissions_json,
            mcp_servers_json = excluded.mcp_servers_json,
            env_requirements_json = excluded.env_requirements_json,
            payload_json = CASE
              WHEN listings.origin_kind = 'curated' AND excluded.origin_kind = 'upstream'
              THEN listings.payload_json
              ELSE excluded.payload_json
            END`
        )
        .bind(
          item.id,
          item.section,
          item.kind,
          item.displayName || item.id,
          item.summary || "",
          item.author || "",
          JSON.stringify(item.categories || []),
          JSON.stringify(item.tags || []),
          item.license || "",
          item.homepage || "",
          item.repository || "",
          item.iconUrl || "",
          item.overviewMarkdown || "",
          item.trustTier || "T3",
          safeBadge,
          item.latestVersion || "0.0.0",
          item.updatedAt || new Date().toISOString(),
          Number(item.popularScore || 0),
          item.status || "live",
          item.hasScripts ? 1 : 0,
          originKind,
          JSON.stringify(item.compat || {}),
          JSON.stringify(item.abilities || {}),
          JSON.stringify(item.permissions || []),
          JSON.stringify(item.mcpServers || []),
          JSON.stringify(item.envRequirements || []),
          JSON.stringify(item)
        )
    );
  }

  // 对账清理已从本次快照移除的旧 curated 条目（避免单条 SQL 超出 D1 绑定参数上限，同时保留 upstream 条目）。
  const existingCurated = await db
    .prepare("SELECT id FROM listings WHERE origin_kind = 'curated'")
    .all();
  for (const row of existingCurated?.results || []) {
    if (row?.id && !activeCuratedIds.has(row.id)) {
      statements.push(
        db.prepare("DELETE FROM listings WHERE id = ? AND origin_kind = 'curated'").bind(row.id)
      );
    }
  }

  // 全量对账更新安全通告，彻底清理已撤回或主键字段（severity/reason）已变更的旧 advisories。
  statements.push(db.prepare("DELETE FROM advisories"));
  for (const adv of snapshot.advisories || []) {
    statements.push(
      db
        .prepare(
          `INSERT INTO advisories (listing_id, severity, reason, yanked, affected_versions_json, updated_at)
           VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(listing_id, severity, reason) DO UPDATE SET
             yanked = excluded.yanked,
             affected_versions_json = excluded.affected_versions_json,
             updated_at = excluded.updated_at`
        )
        .bind(
          adv.listingId,
          adv.severity || "high",
          adv.reason || "",
          adv.yanked ? 1 : 0,
          JSON.stringify(adv.affectedVersions || []),
          new Date().toISOString()
        )
    );
  }

  if (statements.length > 0 && typeof db.batch === "function") {
    await db.batch(statements);
  } else {
    for (const stmt of statements) {
      await stmt.run();
    }
  }
}

/**
 * 查找指定条目及版本命中的安全通告（若有多条取最高严重度）。
 */
function findAdvisory(advisories, listingId, version) {
  const rank = { critical: 4, high: 3, medium: 2, low: 1 };
  let best = null;
  for (const adv of advisories || []) {
    if (adv.listingId !== listingId) {
      continue;
    }
    const affected = Array.isArray(adv.affectedVersions) ? adv.affectedVersions : [];
    const matched =
      affected.length === 0 ||
      affected.includes("*") ||
      (version && affected.includes(version));
    if (!matched) {
      continue;
    }
    if (!best || (rank[adv.severity] || 0) > (rank[best.severity] || 0)) {
      best = adv;
    }
  }
  return best;
}

/**
 * 简单 SemVer 比较（支持 `major.minor.patch` 与基础 prerelease 区分）。
 */
function compareSemver(a, b) {
  const parse = (v) => {
    const clean = String(v || "").trim().replace(/^v/i, "");
    const [core, pre = ""] = clean.split("-", 2);
    const parts = core.split(".").map((n) => Number.parseInt(n, 10) || 0);
    return {
      major: parts[0] || 0,
      minor: parts[1] || 0,
      patch: parts[2] || 0,
      pre,
    };
  };
  const pa = parse(a);
  const pb = parse(b);
  for (const key of ["major", "minor", "patch"]) {
    if (pa[key] !== pb[key]) {
      return pa[key] > pb[key] ? 1 : -1;
    }
  }
  if (pa.pre === pb.pre) {
    return 0;
  }
  if (!pa.pre) {
    return 1;
  }
  if (!pb.pre) {
    return -1;
  }
  return pa.pre > pb.pre ? 1 : -1;
}

/**
 * 合并上游 MCP/Skill 镜像条目至现有快照：
 * 精选条目（curated）永远具有更高优先级，按 `id` 或 `repository` 去重，绝不覆盖精选文案与徽章；
 * 上游条目仅允许 `upstream` 或 `community` 徽章，禁止伪造 `official` / `verified`。
 */
export function mergeUpstreamItems(snapshot, upstreamItems) {
  const existingIds = new Set();
  const existingRepos = new Set();
  for (const item of snapshot.items || []) {
    existingIds.add(String(item.id || "").toLowerCase());
    if (item.repository) {
      existingRepos.add(String(item.repository).trim().replace(/\/+$/, "").toLowerCase());
    }
  }

  const merged = [...(snapshot.items || [])];
  for (const candidate of upstreamItems || []) {
    const id = String(candidate.id || "").toLowerCase();
    const repo = String(candidate.repository || "").trim().replace(/\/+$/, "").toLowerCase();
    if (!id || existingIds.has(id) || (repo && existingRepos.has(repo))) {
      continue;
    }
    existingIds.add(id);
    if (repo) {
      existingRepos.add(repo);
    }
    const badge = candidate.verificationBadge === "upstream" ? "upstream" : "community";
    merged.push({
      ...candidate,
      verificationBadge: badge,
      originKind: "upstream",
    });
  }

  return {
    ...snapshot,
    items: merged,
  };
}

function handleMeta(loaded, env) {
  const pubkeys = String(env.MARKET_ED25519_PUBKEYS || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

  return jsonResponse({
    protocol: PROTOCOL_VERSION,
    name: loaded.snapshot.sourceName || env.MARKET_SOURCE_NAME || DEFAULT_SOURCE_NAME,
    sections: ["plugins", "mcp_skills"],
    ed25519_pubkeys: pubkeys,
    etag: loaded.etag,
    itemCount: loaded.snapshot.items.length,
  });
}

function handleCatalog(loaded, url) {
  const params = url.searchParams;
  const section = (params.get("section") || "").trim();
  const kind = (params.get("kind") || "").trim();
  const tier = (params.get("tier") || "").trim().toUpperCase();
  const badge = (params.get("badge") || "").trim().toLowerCase();
  const category = (params.get("category") || "").trim().toLowerCase();
  const q = (params.get("q") || "").trim().toLowerCase();
  const sort = (params.get("sort") || "popular").trim().toLowerCase();
  const rawLimit = Number.parseInt(params.get("limit") || String(DEFAULT_LIMIT), 10);
  const limit = Number.isFinite(rawLimit)
    ? Math.max(1, Math.min(MAX_LIMIT, rawLimit))
    : DEFAULT_LIMIT;
  const rawCursor = Number.parseInt(params.get("cursor") || "0", 10);
  const offset = Number.isFinite(rawCursor) && rawCursor > 0 ? rawCursor : 0;

  if (section && !SECTIONS.has(section)) {
    return errorResponse(400, "invalid_section", `不支持的分区参数: ${section}`);
  }
  if (kind && !KINDS.has(kind)) {
    return errorResponse(400, "invalid_kind", `不支持的资产类型: ${kind}`);
  }
  if (tier && !TRUST_TIERS.has(tier)) {
    return errorResponse(400, "invalid_tier", `不支持的信任分级: ${tier}`);
  }
  if (badge && !BADGES.has(badge)) {
    return errorResponse(400, "invalid_badge", `不支持的背书等级: ${badge}`);
  }

  let filtered = loaded.snapshot.items.filter((item) => {
    if (item.status === "unlisted") {
      return false;
    }
    if (section && item.section !== section) {
      return false;
    }
    if (kind && item.kind !== kind) {
      return false;
    }
    if (tier && String(item.trustTier || "").toUpperCase() !== tier) {
      return false;
    }
    if (badge && String(item.verificationBadge || "").toLowerCase() !== badge) {
      return false;
    }
    if (category) {
      const cats = (item.categories || []).map((c) => String(c).toLowerCase());
      if (!cats.includes(category)) {
        return false;
      }
    }
    if (q) {
      const haystack = [
        item.id,
        item.displayName,
        item.summary,
        item.author,
        ...(item.tags || []),
        ...(item.categories || []),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      if (!haystack.includes(q)) {
        return false;
      }
    }
    return true;
  });

  filtered = [...filtered].sort((a, b) => {
    if (sort === "updated") {
      return String(b.updatedAt || "").localeCompare(String(a.updatedAt || ""));
    }
    if (sort === "name") {
      return String(a.displayName || a.id).localeCompare(String(b.displayName || b.id), "zh-CN");
    }
    const scoreDiff = Number(b.popularScore || 0) - Number(a.popularScore || 0);
    if (scoreDiff !== 0) {
      return scoreDiff;
    }
    const badgeDiff =
      (BADGE_RANK[b.verificationBadge] || 0) - (BADGE_RANK[a.verificationBadge] || 0);
    if (badgeDiff !== 0) {
      return badgeDiff;
    }
    return String(a.id).localeCompare(String(b.id));
  });

  const totalEstimate = filtered.length;
  const page = filtered.slice(offset, offset + limit).map((item) => {
    const advisory =
      item.advisory || findAdvisory(loaded.snapshot.advisories, item.id, item.latestVersion);
    return advisory ? { ...item, advisory } : item;
  });
  const nextCursor = offset + limit < totalEstimate ? String(offset + limit) : "";

  return jsonResponse({
    items: page,
    ...(nextCursor ? { nextCursor } : {}),
    totalEstimate,
  });
}

function handleGetItem(loaded, namespace, slug) {
  const listingId = `${decodeURIComponent(namespace)}/${decodeURIComponent(slug)}`;
  const found = loaded.snapshot.items.find((item) => item.id === listingId);
  if (!found) {
    return errorResponse(404, "listing_not_found", `未找到市场条目: ${listingId}`);
  }
  const advisory =
    found.advisory || findAdvisory(loaded.snapshot.advisories, found.id, found.latestVersion);
  return jsonResponse(advisory ? { ...found, advisory } : found);
}

async function handleUpdatesCheck(loaded, request) {
  let body;
  try {
    body = await request.json();
  } catch {
    return errorResponse(400, "invalid_json", "请求体必须是合法 JSON");
  }
  const requested = Array.isArray(body?.items) ? body.items : [];
  const byId = new Map(loaded.snapshot.items.map((item) => [item.id, item]));
  const updates = [];

  for (const entry of requested) {
    const id = String(entry?.id || "").trim();
    const installedVersion = String(entry?.version || "").trim();
    if (!id) {
      continue;
    }
    const listing = byId.get(id);
    if (!listing) {
      continue;
    }
    const advisory = findAdvisory(loaded.snapshot.advisories, id, installedVersion);
    const versionEntry = (listing.versions || []).find((v) => v.version === installedVersion);
    const isYanked =
      listing.status === "yanked" ||
      versionEntry?.status === "yanked" ||
      Boolean(advisory?.yanked);

    const latestVersion = listing.latestVersion || installedVersion;
    const updateAvailable =
      Boolean(latestVersion) &&
      latestVersion !== installedVersion &&
      compareSemver(latestVersion, installedVersion) > 0;

    updates.push({
      id,
      latestVersion,
      updateAvailable,
      yanked: isYanked,
      ...(advisory?.severity ? { advisorySeverity: advisory.severity } : {}),
      ...(advisory?.reason ? { advisoryReason: advisory.reason } : {}),
    });
  }

  return jsonResponse({ updates }, 200, { "cache-control": "no-store" });
}

function handleSnapshot(loaded, request, env) {
  const ifNoneMatch = request.headers.get("if-none-match");
  if (ifNoneMatch && ifNoneMatch.trim() === loaded.etag) {
    return new Response(null, {
      status: 304,
      headers: {
        etag: loaded.etag,
        "cache-control": "public, max-age=60",
        "access-control-allow-origin": "*",
      },
    });
  }

  const headers = new Headers({
    "content-type": "application/json; charset=utf-8",
    "x-content-type-options": "nosniff",
    etag: loaded.etag,
    "cache-control": "public, max-age=60",
    "access-control-allow-origin": "*",
  });
  if (env.MARKET_SNAPSHOT_SIG) {
    headers.set("x-verdor-market-sig", env.MARKET_SNAPSHOT_SIG);
  }
  return new Response(loaded.body, { status: 200, headers });
}

/**
 * 处理 `GET /bundles/*` 受控资源包下载：
 * 严格校验白名单路径（拒绝 `..`、控制字符、反斜杠、编码绕过与非 `.zip` 后缀），
 * 从 R2 `env.MARKET_ASSETS` 读取对象并返回 `application/zip`；未绑定或未命中严格返回 404 JSON，绝不回落 SPA。
 */
async function handleBundleDownload(request, rawPathname, env = {}) {
  if (request.method !== "GET" && request.method !== "HEAD") {
    return errorResponse(405, "method_not_allowed", "资源包下载仅支持 GET 或 HEAD 请求");
  }

  if (!rawPathname.startsWith("/bundles/") || CONTROL_CHAR_RE.test(rawPathname) || rawPathname.includes("\\")) {
    return errorResponse(400, "invalid_bundle_path", "非法的资源包路径");
  }

  const objectKey = rawPathname.slice(1);
  let decodedKey;
  try {
    decodedKey = decodeURIComponent(objectKey);
  } catch {
    return errorResponse(400, "invalid_bundle_path", "非法的资源包路径编码");
  }

  if (
    decodedKey !== objectKey ||
    CONTROL_CHAR_RE.test(decodedKey) ||
    decodedKey.includes("..") ||
    decodedKey.includes("\\") ||
    !decodedKey.endsWith(".zip") ||
    !BUNDLE_KEY_RE.test(decodedKey)
  ) {
    return errorResponse(400, "invalid_bundle_path", "资源包路径不在受控白名单内");
  }

  if (!env.MARKET_ASSETS || typeof env.MARKET_ASSETS.get !== "function") {
    return errorResponse(404, "bundle_not_found", `资源包不存在: ${objectKey}`);
  }

  const obj = await env.MARKET_ASSETS.get(objectKey);
  if (!obj) {
    return errorResponse(404, "bundle_not_found", `资源包不存在: ${objectKey}`);
  }

  let rawEtag =
    (typeof obj.httpEtag === "string" && obj.httpEtag.trim()) ||
    (typeof obj.etag === "string" && obj.etag.trim()) ||
    "";
  let payload = obj.body;
  if (!rawEtag) {
    const buf =
      typeof obj.arrayBuffer === "function"
        ? await obj.arrayBuffer()
        : payload instanceof Uint8Array
          ? payload
          : new Uint8Array(0);
    const hash = await sha256Hex(buf);
    rawEtag = `"${hash.slice(0, 32)}"`;
    payload = buf;
  } else if (!rawEtag.startsWith('"')) {
    rawEtag = `"${rawEtag}"`;
  } else if (payload === undefined && typeof obj.arrayBuffer === "function") {
    payload = await obj.arrayBuffer();
  }

  const ifNoneMatch = request.headers.get("if-none-match");
  if (ifNoneMatch && ifNoneMatch.trim() === rawEtag) {
    return new Response(null, {
      status: 304,
      headers: {
        etag: rawEtag,
        "x-content-type-options": "nosniff",
        "cache-control": "public, max-age=3600",
        "access-control-allow-origin": "*",
      },
    });
  }

  const headers = new Headers({
    "content-type": "application/zip",
    "x-content-type-options": "nosniff",
    etag: rawEtag,
    "cache-control": "public, max-age=3600",
    "access-control-allow-origin": "*",
  });
  if (typeof obj.size === "number" && Number.isFinite(obj.size)) {
    headers.set("content-length", String(obj.size));
  }

  return new Response(request.method === "HEAD" ? null : payload, {
    status: 200,
    headers,
  });
}

async function handleInternalSync(request, env) {
  const secret = String(env.SYNC_HMAC_SECRET || "").trim();
  if (!secret) {
    return errorResponse(503, "sync_unconfigured", "服务端尚未配置 SYNC_HMAC_SECRET");
  }

  const timestamp = (request.headers.get("x-verdor-sync-timestamp") || "").trim();
  const signature = (request.headers.get("x-verdor-sync-signature") || "").trim().toLowerCase();
  if (!timestamp || !signature) {
    return errorResponse(401, "missing_signature", "缺少同步签名头");
  }

  const tsNum = Number.parseInt(timestamp, 10);
  if (!Number.isFinite(tsNum) || Math.abs(Date.now() - tsNum * 1000) > MAX_SYNC_SKEW_MS) {
    return errorResponse(401, "stale_timestamp", "同步时间戳超出允许窗口");
  }

  const rawBody = await request.text();
  const expected = await computeSyncSignature(secret, timestamp, rawBody);
  if (!timingSafeEqualHex(expected, signature)) {
    return errorResponse(403, "invalid_signature", "同步签名校验失败");
  }

  let payload;
  try {
    payload = JSON.parse(rawBody);
  } catch {
    return errorResponse(400, "invalid_json", "同步载荷必须是合法 JSON");
  }
  if (!payload || payload.protocol !== PROTOCOL_VERSION || !Array.isArray(payload.items)) {
    return errorResponse(400, "invalid_snapshot", "同步载荷不符合 verdor-market.v1 快照契约");
  }

  const saved = await persistSnapshot(payload, env);
  return jsonResponse(
    {
      ok: true,
      etag: saved.etag,
      itemCount: saved.snapshot.items.length,
      advisoryCount: saved.snapshot.advisories.length,
    },
    200,
    { "cache-control": "no-store" }
  );
}

/**
 * 定时上游同步逻辑：从只读白名单上游拉取 MCP/Skill 镜像条目并按精选优先原则合并。
 */
export async function syncUpstreamCatalog(env = {}, fetchImpl = fetch) {
  if (String(env.UPSTREAM_SYNC_ENABLED || "true").toLowerCase() !== "true") {
    return { skipped: true, added: 0 };
  }
  const endpoint = (env.UPSTREAM_MCP_REGISTRY_URL || "").trim();
  if (!endpoint) {
    return { skipped: true, added: 0, reason: "no upstream endpoint configured" };
  }
  if (!isSafePublicHttpsUrl(endpoint)) {
    throw new Error("upstream endpoint rejected by SSRF policy");
  }

  const current = await loadSnapshot(env);
  const resp = await fetchImpl(endpoint, {
    headers: { accept: "application/json", "user-agent": "VerdorPlugins-Sync/1" },
  });
  if (!resp.ok) {
    throw new Error(`upstream sync failed with HTTP ${resp.status}`);
  }
  const data = await resp.json();
  const rawServers = Array.isArray(data?.servers) ? data.servers : [];
  const upstreamItems = [];
  for (const srv of rawServers) {
    const slug = normalizeUpstreamSlug(srv?.name);
    if (!slug) {
      continue;
    }

    const rawRemoteUrl = String(srv?.remotes?.[0]?.url || "").trim();
    if (rawRemoteUrl && !isSafePublicHttpsUrl(rawRemoteUrl)) {
      // 显式配置了回环/内网/非 HTTPS 远程端点的上游条目直接过滤丢弃，阻断 SSRF 投毒。
      continue;
    }

    const rawRepoUrl = String(srv?.repository?.url || "").trim();
    if (rawRepoUrl && !isSafePublicHttpsUrl(rawRepoUrl)) {
      continue;
    }

    const isRemote = Boolean(rawRemoteUrl);
    const artifacts = isRemote
      ? [{ target: "any", format: "remote_mcp", url: rawRemoteUrl }]
      : [];
    const itemStatus = artifacts.length > 0 ? "live" : "unlisted";
    const version = String(srv?.version || "0.1.0");

    upstreamItems.push({
      schemaVersion: 1,
      id: `community/${slug}`,
      section: "mcp_skills",
      kind: "mcp_server",
      displayName: String(srv?.title || srv?.name || slug).slice(0, 80),
      summary: String(srv?.description || "来自社区 MCP 注册表的外部服务条目。").slice(0, 140),
      author: String(srv?.vendor || "Community"),
      categories: ["mcp"],
      tags: ["mcp", "upstream"],
      license: String(srv?.license || "Unknown"),
      repository: rawRepoUrl,
      overviewMarkdown: `## 能做什么\n\n${String(srv?.description || "上游同步 MCP 服务。")}\n\n## 工作方式\n\n通过标准 MCP 协议接入当前设备。\n\n## 使用准备\n\n安装前请核对端点地址或本机启动命令。\n\n## 权限与数据去向\n\n由社区上游注册表同步，安装前请确认信任范围。`,
      trustTier: isRemote ? "T1" : "T3",
      verificationBadge: "upstream",
      latestVersion: version,
      updatedAt: String(srv?.updatedAt || new Date().toISOString()),
      status: itemStatus,
      hasScripts: false,
      versions: [
        {
          version,
          status: itemStatus,
          artifacts,
        },
      ],
    });
  }

  const before = current.snapshot.items.length;
  const merged = mergeUpstreamItems(current.snapshot, upstreamItems);
  if (merged.items.length > before) {
    await persistSnapshot(merged, env);
  }
  return { skipped: false, added: merged.items.length - before };
}

/**
 * 供单元测试清理内存状态。
 */
export function resetMemorySnapshotForTests() {
  memorySnapshot = null;
}

export default {
  async fetch(request, env = {}, ctx) {
    if (request.method === "OPTIONS") {
      return new Response(null, {
        status: 204,
        headers: {
          "access-control-allow-origin": "*",
          "access-control-allow-methods": "GET, POST, OPTIONS",
          "access-control-allow-headers":
            "content-type, authorization, if-none-match, x-verdor-sync-timestamp, x-verdor-sync-signature",
          "access-control-max-age": "86400",
        },
      });
    }

    const url = new URL(request.url);
    const rawPathname = url.pathname || "/";
    const pathname = rawPathname.replace(/\/+$/, "") || "/";

    if (pathname === "/bundles" || rawPathname.startsWith("/bundles/")) {
      return handleBundleDownload(request, rawPathname, env);
    }

    if (request.method === "GET" && pathname === "/api/v1/meta") {
      const loaded = await loadSnapshot(env);
      return handleMeta(loaded, env);
    }

    if (request.method === "GET" && pathname === "/api/v1/catalog") {
      const loaded = await loadSnapshot(env);
      return handleCatalog(loaded, url);
    }

    if (request.method === "GET" && pathname.startsWith("/api/v1/items/")) {
      const parts = pathname.slice("/api/v1/items/".length).split("/");
      if (parts.length !== 2 || !parts[0] || !parts[1]) {
        return errorResponse(400, "invalid_listing_id", "条目路径必须为 /api/v1/items/:namespace/:slug");
      }
      const loaded = await loadSnapshot(env);
      return handleGetItem(loaded, parts[0], parts[1]);
    }

    if (request.method === "POST" && pathname === "/api/v1/updates/check") {
      const loaded = await loadSnapshot(env);
      return handleUpdatesCheck(loaded, request);
    }

    if (request.method === "GET" && pathname === "/api/v1/snapshot") {
      const loaded = await loadSnapshot(env);
      return handleSnapshot(loaded, request, env);
    }

    if (request.method === "POST" && pathname === "/api/internal/v1/sync") {
      return handleInternalSync(request, env);
    }

    if (pathname.startsWith("/api/")) {
      return errorResponse(404, "not_found", `未找到接口路径: ${pathname}`);
    }

    if (env.ASSETS && typeof env.ASSETS.fetch === "function") {
      return env.ASSETS.fetch(request);
    }
    return errorResponse(404, "not_found", "静态门户未挂载");
  },

  async scheduled(_controller, env, ctx) {
    const task = syncUpstreamCatalog(env).catch(() => ({ skipped: true, added: 0 }));
    if (ctx && typeof ctx.waitUntil === "function") {
      ctx.waitUntil(task);
    } else {
      await task;
    }
  },
};
