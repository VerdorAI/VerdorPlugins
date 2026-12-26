<!-- init-deep:synced@031fcfe -->

# worker · 知识索引

## 概述

`worker/` 是 `plugins.verdor.dev` 的 Cloudflare Workers 边缘只读市场服务（零外部依赖 ESM），基于标准 Fetch API、WebCrypto、Cloudflare D1（SQLite + FTS5）与 R2 对象存储实现 `verdor-market.v1` 公开检索/快照/更新检查 API、`/bundles/*` 受控资源包直发、CI HMAC-SHA256 签名同步对账以及每 30 分钟一次的上游目录定时同步。

## 目录结构

```text
worker/
├── src/
│   └── worker.mjs                      # Worker 主入口（fetch + scheduled）与所有导出工具函数
├── migrations/
│   ├── 0001_init.sql                   # D1 初始化表结构（listings / versions / artifacts / FTS5 / advisories / sync_state）
│   └── 0002_allow_upstream_badge.sql   # D1 增量迁移：放行 verification_badge='upstream' 并保全子表外键数据
└── test/
    └── worker.test.mjs                 # Node.js 22 原生 node:test 单元测试（含内存 D1 模拟器）
```

> 配套部署与门户文件位于仓库根目录：[`wrangler.toml`](../wrangler.toml)、[`web/index.html`](../web/index.html)、[`scripts/deploy-market.sh`](../scripts/deploy-market.sh) 与 [`.github/workflows/sync-publish.yml`](../.github/workflows/sync-publish.yml)。

## 导航指南

| 任务 | 位置 | 说明 |
| --- | --- | --- |
| 修改公开只读 API 路由、过滤排序或 ETag 协商 | [`src/worker.mjs`](./src/worker.mjs) | `handleMeta`、`handleCatalog`、`handleGetItem`、`handleUpdatesCheck`、`handleSnapshot` |
| 调整 `/bundles/*` R2 资源包直发与白名单校验 | [`src/worker.mjs`](./src/worker.mjs) | `handleBundleDownload`、`BUNDLE_KEY_RE`（禁路径穿越与 SPA 回退） |
| 调整 CI 签名同步、防重放窗口或 D1 对账清理 | [`src/worker.mjs`](./src/worker.mjs) | `handleInternalSync`、`computeSyncSignature`、`persistSnapshot`、`upsertSnapshotToD1` |
| 修改 Cron 上游同步与精选优先去重策略 | [`src/worker.mjs`](./src/worker.mjs) | `syncUpstreamCatalog`、`mergeUpstreamItems`、`isSafePublicHttpsUrl`、`normalizeUpstreamSlug` |
| 新增或演进 D1 数据库表结构与约束 | [`migrations/0001_init.sql`](./migrations/0001_init.sql) · [`migrations/0002_allow_upstream_badge.sql`](./migrations/0002_allow_upstream_badge.sql) | 按序编号的 SQLite/D1 迁移脚本 |
| 补充 API、安全边界与 D1 对账单元测试 | [`test/worker.test.mjs`](./test/worker.test.mjs) | `createMockD1()`、全端点与真实 [`verdor-market.index.json`](../registry/verdor-market.index.json) 联测 |

## 约定

1. **零外部依赖跨运行时 ESM**：`src/worker.mjs` 仅使用标准 Fetch API 与 WebCrypto（`crypto.subtle`），不引入 npm 依赖或 Node 专有 API，确保同时在 Cloudflare Workers 与 Node.js 22+ `node --test` 中无构建直接运行。
2. **公开路由与静态门户边界（对齐 [`wrangler.toml`](../wrangler.toml)）**：
   - `run_worker_first = ["/api/*", "/bundles/*"]`，其余路径由 `ASSETS` 绑定承载零 CDN 双主题门户 [`web/index.html`](../web/index.html)；
   - `GET /api/v1/catalog` 自动过滤 `status === "unlisted"` 条目；`GET /api/v1/snapshot` 返回强 `ETag` 并响应 `If-None-Match` -> `304 Not Modified`；
   - `GET /bundles/*` 仅放行匹配 `BUNDLE_KEY_RE`（`bundles/(skills|plugins|mcps)/<ns>/<slug>/<file>.zip`）的常规路径，未命中 R2 或未绑定 `MARKET_ASSETS` 时严格返回 404 JSON，**绝不回退 SPA HTML**。
3. **快照读取优先级与写入对账**：
   - 读取优先级：`MARKET_DB`（D1 非空） -> `MARKET_ASSETS`（R2 `SNAPSHOT_OBJECT_KEY`） -> `env.STATIC_SNAPSHOT` -> 进程内存缓存 `memorySnapshot`；
   - `POST /api/internal/v1/sync` 校验 `X-Verdor-Sync-Timestamp`（5 分钟防重放窗口）与 `X-Verdor-Sync-Signature`（`HMAC-SHA256(SYNC_HMAC_SECRET, "${ts}.${rawBody}")` 常量时间比对），同步写入 R2 与 D1；
   - `upsertSnapshotToD1()` 采用「精选保护 + 清理下架 + 通告全量对账」策略：禁止 `upstream` 覆盖已有 `curated` 记录，删除本次快照中已移除的旧 `curated` 条目（保留 `upstream`），并先清后插重建 `advisories`。
4. **上游定时同步安全约束（`scheduled()`）**：
   - 每 30 分钟触发一次（`crons = ["*/30 * * * *"]`），未配置 `UPSTREAM_MCP_REGISTRY_URL` 时安全跳过；
   - 拉取地址、远程 MCP 端点与仓库链接均须通过 `isSafePublicHttpsUrl()`（阻断 `http:`、内嵌凭据、回环/私网 IPv4 & IPv6、`.local`/`.internal`、单标签主机名）；
   - 上游条目仅允许 `verificationBadge: "upstream"` 或 `"community"`，严禁伪造 `official`/`verified`，且按 `id` 或归一化 `repository` 去重时不覆盖精选条目；无有效远程端点的条目置为 `status: "unlisted"`。
5. **Cloudflare D1 迁移写法**：Cloudflare D1 迁移在隐式事务中执行，重建带外键约束的父表时须按 `0002_allow_upstream_badge.sql` 范式先备份子表（`listing_versions`、`version_artifacts`）再重建并回填，切勿手写 `BEGIN`/`COMMIT` 或遗漏 `DROP TABLE` 引发外键级联丢失。

## 反模式

- **在 `/api/*` 或 `/bundles/*` 未命中时放任落入 `env.ASSETS.fetch(request)`**：由于 `wrangler.toml` 启用了 `not_found_handling = "single-page-application"`，透传到静态资源会把 404 伪装成 HTTP 200 的 `index.html`，破坏客户端下载器与校验和校验。
- **使用普通 `===` 比较 HMAC 签名或跳过时间戳窗口**：会引入时序侧信道或重放攻击风险，必须使用 `timingSafeEqualHex()` 与 `MAX_SYNC_SKEW_MS`。
- **在上游合并中覆盖已有精选条目或放宽 `verification_badge` 校验**：会破坏精选文案/背书可信度或违反 D1 `CHECK` 约束（`official`/`verified`/`upstream`/`community`）。
- **直接修改已发布到生产的 `0001_init.sql` / `0002_allow_upstream_badge.sql`**：已执行的 D1 迁移不会重跑，任何表结构演进必须新增 `0003_*.sql` 增量脚本。
- **单测之间忘记清理模块级 `memorySnapshot`**：跨用例复用内存快照会造成测试污染，应在 `beforeEach` 中调用 `resetMemorySnapshotForTests()`。

## 调试路径

1. **运行完整 Worker 单元测试**（需 Node.js 22+，零外部依赖）：
   ```bash
   make test-worker
   # 或直接运行单个文件并过滤用例名
   node --test worker/test/worker.test.mjs
   ```
2. **排查生产同步失败（`sync-publish.yml` 401/403/503 或快照不匹配）**：
   - `503 sync_unconfigured`：Worker 未注入 `SYNC_HMAC_SECRET`，核查 GitHub Secret `VERDOR_MARKET_SYNC_SECRET` 与 [`scripts/deploy-market.sh`](../scripts/deploy-market.sh) 的 `--secrets-file`；
   - `401 stale_timestamp` / `403 invalid_signature`：核对请求头 `X-Verdor-Sync-Timestamp` 与签名原文 `"${ts}." + rawBody`（未二次重排 JSON 字节）；
   - 快照核对失败：确认 [`.github/workflows/sync-publish.yml`](../.github/workflows/sync-publish.yml) 执行前已通过 `make check-index`，并检查 D1 迁移是否已应用 `0002_allow_upstream_badge.sql`。
3. **排查 `/bundles/*` 下载返回 400 或 404**：对照 `BUNDLE_KEY_RE` 检查路径格式是否为 `/bundles/(skills|plugins|mcps)/<ns>/<slug>/<file>.zip`（不含 URL 编码字符、`..` 或大写命名空间），再确认对应对象已上传至 R2 存储桶 `verdor-plugins-assets`。
4. **离线预览静态门户**：[`web/index.html`](../web/index.html) 直接调用同源 `/api/v1/catalog`，请求失败时自动提示「离线静态预览模式」；联调时可通过 `wrangler dev` 挂载本地 Worker 与 D1 预览完整交互。
