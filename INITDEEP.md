<!-- init-deep:synced@031fcfe -->

# VerdorPlugins · 知识索引

## 概述

`VerdorPlugins` 是幽篁（Verdor，`verdor.dev`）体系的官方插件市场、参考插件源码、双区精选目录与社区插件注册表仓库，同时承载 `plugins.verdor.dev` 边缘市场服务与零 CDN 静态门户（Go 1.26 + 零依赖 Python 3 治理工具链 + 零依赖 Cloudflare Workers ESM）。仓库以「官方源码与内置目录（`official/`）+ 社区清单（`community/`）+ 双区精选 MCP/Skill 与双总索引（`registry/`）+ JSON Schema（`schemas/`）+ 校验发布脚本（`scripts/`）+ 边缘只读 API 与静态门户（`worker/`、`web/`）」分层组织，所有运行时插件最终由 `VerdorDaemon` 单点托管执行。

## 目录结构

```text
VerdorPlugins/
├── official/                       # 官方参考插件源码（5 Go gRPC + 1 零依赖 WASM + 1 MCP）与 builtin-catalog/（详见子索引）
├── community/                      # 社区插件登记清单（仅 listing.json / manifest.json / README.md，含 3 类运行时示例）
│   ├── README.md                   # 社区插件登记示例说明
│   ├── github-url-preview/         # WASM 链接卡片参考登记
│   ├── postgres-readonly-mcp/      # MCP 协议适配器参考登记
│   └── obsidian-vault-notes/       # gRPC 独立子进程参考登记
├── registry/                       # 分类、双区精选条目、上游白名单、安全通告与自动生成的双总索引
│   ├── categories.json             # 8 个有效分类定义（builtin / template / developer-tools / productivity / devops / database / mcp / sandbox）
│   ├── upstream-sources.json       # 上游只读同步白名单源声明（Official MCP Registry / Official Skills）
│   ├── advisories.json             # 安全通告与 yanked 撤回清单
│   ├── mcps/                       # 双区精选 MCP Server 条目（verdor/context7-docs、verdor/filesystem-local，含 OVERVIEW.md）
│   ├── skills/                     # 双区精选 Skill 条目（verdor/code-review，含 OVERVIEW.md 与 SKILL.md）
│   ├── index.json                  # 兼容旧版插件总索引（自动生成，当前 11 条：1 builtin + 7 official + 3 community）
│   └── verdor-market.index.json    # verdor-market.v1 双区市场快照索引（自动生成，当前 13 条：3 live + 10 unlisted）
├── schemas/                        # JSON Schema v1（manifest / marketplace-entry / market-listing）
├── scripts/                        # 零依赖 Python 校验、4 类安全 PR 门禁、双索引构建与 Cloudflare 部署脚本（详见子索引）
├── worker/                         # Cloudflare Workers 边缘只读 API、D1 迁移脚本与 node:test 单测（详见子索引）
├── web/                            # 离线可用、零 CDN 双主题静态市场浏览门户（index.html）
├── wrangler.toml                   # Cloudflare Workers + D1 + R2 + Cron（*/30 * * * *）部署清单
├── .github/                        # GitHub 托管 CI（validate-registry.yml）、市场发布（sync-publish.yml）与 Issue/PR 模板
├── Makefile                        # validate / build-index / check-index / test / test-* / build-wasm / clean 入口
├── go.mod                          # 官方 Go gRPC 插件共用模块（replace => ../VerdorDaemon，配套 go.sum）
├── README.md                       # 简体中文仓库说明与发布指引（另附 README.en.md）
├── CONTRIBUTING.md                 # 上架规范、安全红线与 PR 流程
├── SECURITY.md                     # 零信任安全底线与漏洞私密上报渠道
└── CODE_OF_CONDUCT.md              # 贡献者行为准则
```

## 导航指南

| 任务 | 位置 | 说明 |
| --- | --- | --- |
| 开发、测试或加固官方 Go gRPC / WASM 插件 | [`official/INITDEEP.md`](./official/INITDEEP.md) | 覆盖 5 个 Go gRPC 插件（含 `demo-diagram`）、零依赖 WASM 模板与 `builtin-catalog/` |
| 修改清单校验、4 类安全 PR 门禁、双索引生成或部署脚本 | [`scripts/INITDEEP.md`](./scripts/INITDEEP.md) | 覆盖 `registry.py`、`market_registry.py`、`deploy-market.sh` 与 `test_*.py` |
| 修改 `plugins.verdor.dev` 边缘 API、`/bundles/*`、D1 迁移或 Cron 同步 | [`worker/INITDEEP.md`](./worker/INITDEEP.md) | 覆盖 `worker.mjs`、D1 迁移 `0001`/`0002` 与 `worker.test.mjs` |
| 查看插件清单字段与 Ability / RSide v2 / 产物 / 独立窗口约束 | [`schemas/manifest.schema.json`](./schemas/manifest.schema.json) | `schemaVersion: 1`、`runtime.kind`（5 种）、28 项 Ability、`windows[]` 蓝图与 58 项固定权限词典 |
| 查看传统市场登记元数据约束 | [`schemas/marketplace-entry.schema.json`](./schemas/marketplace-entry.schema.json) | `official/` 与 `community/` 下 `listing.json` 必填字段与 `source.artifacts` 规范 |
| 查看 `verdor-market.v1` 双区精选条目契约 | [`schemas/market-listing.schema.json`](./schemas/market-listing.schema.json) | `registry/{plugins,mcps,skills}/<ns>/<slug>/listing.json` 契约 |
| 增删分类、配置上游白名单或发布安全通告 | [`registry/categories.json`](./registry/categories.json) · [`registry/upstream-sources.json`](./registry/upstream-sources.json) · [`registry/advisories.json`](./registry/advisories.json) | 变更后须执行 `make build-index` 同步更新双索引 |
| 修改静态市场浏览门户页面 | [`web/index.html`](./web/index.html) | 单文件零 CDN 双主题门户，同源调用 `/api/v1/catalog` 并支持离线降级提示 |
| 新增社区插件登记 | [`CONTRIBUTING.md`](./CONTRIBUTING.md) · [`community/README.md`](./community/README.md) | 目录规范、合规硬门禁与 3 类运行时登记示例 |
| 调整 CI 校验与官方市场签名发布工作流 | [`.github/workflows/validate-registry.yml`](./.github/workflows/validate-registry.yml) · [`.github/workflows/sync-publish.yml`](./.github/workflows/sync-publish.yml) | 均运行于 `ubuntu-latest`，覆盖三端测试、5 插件编译、WASM 构建与 HMAC 签名发布 |

## 代码地图

| 模块 / 文件 | 职责与核心入口 | 备注 |
| --- | --- | --- |
| [`scripts/registry.py`](./scripts/registry.py) | `discover_plugin_dirs()`、`validate_manifest()`、`validate_listing()`、`build_index_document()`、`main()` | 统一校验并同步产出 [`registry/index.json`](./registry/index.json) 与 [`registry/verdor-market.index.json`](./registry/verdor-market.index.json) |
| [`scripts/market_registry.py`](./scripts/market_registry.py) | `validate_curated_entry()`、`derive_trust_tier()`、`convert_legacy_plugin_to_market_item()`、`build_market_snapshot()` | 4 类安全 PR 门禁、单调风险分级与 `verdor-market.v1` 快照构建 |
| [`scripts/deploy-market.sh`](./scripts/deploy-market.sh) | Wrangler v4.171.0 自动化发布脚本 | 临时替换 [`wrangler.toml`](./wrangler.toml) D1 占位 ID、试打包、D1 远端迁移与密钥注入 |
| [`worker/src/worker.mjs`](./worker/src/worker.mjs) | `fetch()`（`/api/v1/*`、`/bundles/*`、`/api/internal/v1/sync`）与 `scheduled()` | 零依赖 ESM；配套 D1 迁移与 `worker/test/worker.test.mjs` |
| [`web/index.html`](./web/index.html) | 零 CDN 双主题静态市场门户 | 通过 `wrangler.toml` `[assets]` 挂载，仅展示目录、风险分级、受控摘要与 CLI 安装命令 |
| [`official/demo-diagram/cmd/plugin-server/main.go`](./official/demo-diagram/cmd/plugin-server/main.go) | `demoDiagramPlugin`：`artifact.type@v1` 五大回调 + `ui.sdui@v1` + `host.artifact@v1` | 附 `main_test.go` 与 `references/{flowchart,sequence}.md` |
| [`official/demo-grpc-plugin/main.go`](./official/demo-grpc-plugin/main.go) | `demoGrpcPlugin`：8 项 `provides`（含 `command.slash@v1`）、5 项 `uses` 与 `HostClient` | 附 `doc.go` 与 `ui/index.html` |
| [`official/demo-wasm-plugin/main.go`](./official/demo-wasm-plugin/main.go) | 4 个 `//go:wasmimport verdor` 与 9 个 `//go:wasmexport`（含 `verdor_alloc`/`verdor_free`） | 独立零依赖 [`official/demo-wasm-plugin/go.mod`](./official/demo-wasm-plugin/go.mod)（`//go:build wasm`） |
| [`official/github-bridge/main.go`](./official/github-bridge/main.go) | `githubBridge`：GitHub Issue/PR 卡片、受审批评论、`git.commit_message@v1` 与 `host.git@v1` | 含 `validateGitHubSlug` 防穿越与 `main_test.go` |
| [`official/linear-workbench/main.go`](./official/linear-workbench/main.go) | `linearWorkbench`：Linear `uiMode: "html"` 看板、斜杠命令、提及补全与会话回读/投递 | 配套 `ui/index.html` |
| [`official/docker-inspector/main.go`](./official/docker-inspector/main.go) | `dockerInspector`：`docker ps` 巡检、TUI 差分渲染与受审批重启 | 含 `validateContainerName` 参数加固与 `main_test.go` |
| [`official/mcp-filesystem/manifest.json`](./official/mcp-filesystem/manifest.json) | `runtime.kind: "mcp"` 映射受管 `mcpServer: "filesystem"` | 无 Go 源码，纯清单声明 |
| [`official/builtin-catalog/verdor-browser/listing.json`](./official/builtin-catalog/verdor-browser/listing.json) | 官方保留通道内置能力说明（`channel: "builtin"`、`installable: false`） | 对应 `manifest.json`（保留前缀 `verdor-*`） |

## 常用命令

```bash
# 1. 校验全部 builtin / official / community 插件与 registry/{mcps,skills} 精选条目
make validate

# 2. 同步重新生成 registry/index.json 与 registry/verdor-market.index.json
make build-index

# 3. CI 同款双索引一致性校验（不落盘修改，任意一份过期返回非零）
make check-index

# 4. 运行全量单元测试（依次执行 Python 安全门禁 + Node Worker API + Go 插件 vet/test）
make test
# 或按子系统分别运行：
make test-registry
make test-worker
make test-go

# 5. 零外部依赖编译官方 WASM 沙箱参考插件至 dist/demo-wasm-plugin/wasm/plugin.wasm
make build-wasm

# 6. 清理构建产物 dist/
make clean
```

## 约定

1. **ID 与通道隔离**：传统插件 `id` 须匹配 `^[a-z][a-z0-9-]{1,47}$` 且与目录名、`listing.json`、`manifest.json` 一致；官方保留前缀 `verdor-*`、`core-*`、`builtin-*`、`system-*` 仅允许在 `official/builtin-catalog/`（`channel: "builtin"` 且 `installable: false`）使用。双区精选条目 `id` 须匹配 `^[a-z][a-z0-9-]{1,31}/[a-z][a-z0-9-]{1,47}$`（`<namespace>/<slug>`）并与 `registry/{plugins,mcps,skills}/<ns>/<slug>/` 路径一致。
2. **开放能力、权限词典与 RSide v2 / 产物 / 独立窗口契约**：`abilities.provides`（12 项，含 `artifact.type@v1`、`ui.window@v1`）与 `abilities.uses`（16 项，含 `host.artifact@v1`、`host.auth@v1`、`host.window@v1`）共 **28 项**开放能力对齐 `VerdorDaemon` `spec/0005`（禁止 `events:*` 通配符、`artifact:erase`、`mcp`/`assets` 声明产物或 `host.window@v1` 及 `mcp` 声明 `ui.window@v1`）；`runtime.kind` 支持 `grpc`/`wasm`/`mcp`/`assets`/`builtin` 且 `minHostProtocol` 上限为 `1`；`rightSide` 支持 v2 蓝图（`chromeMode`/`keepAlive`/`views` 上限 16/乐观模板上限 256 字节，`defaultWidthRatio` 须位于 `[0.45, 0.80]`）；`windows` 支持独立面板/悬浮挂件蓝图（上限 8 项，至多 1 个 `autoOpenOnEnable: true`）；`artifactTypes` 强制 `camelCase` 且禁覆盖内置 `document`/`web`。注：市场侧静态门禁（20 顶层字段含 `settings`/`slashCommands`，58 项固定权限 + 3 类模式词典严格白名单）与 `VerdorDaemon/internal/plugin/manifest.go`（18 顶层字段，部分域封闭校验 + 运行时按 `*ForAuth` 复核）并非完全同构，具体运行时支持边界以 `spec/0005` 与 `design/0014` 为准。
3. **双区市场 4 类安全门禁与 BUG 0183 防死链红线**：`registry/{plugins,mcps,skills}/` 条目须配受控 `OVERVIEW.md`（<= 32 KiB、禁徽章与安装命令块、禁冗余章节），`skill` 须配 `SKILL.md`（防外泄扫描、总大小 <= 5 MiB、含 `scripts/` 自动升格 `T3`）；风险分级严格按 `T3 > T2 > T1 > T0` 静态推导；legacy 投影严禁以 `manifestSha256` 冒充压缩包哈希或拼接 `/releases/releases/`，尚无独立真实压缩包 `source.artifacts` 的条目一律下沉为 `status: "unlisted"`。
4. **安全与文件卫生**：全仓禁止提交符号链接、硬编码明文凭据或闭源二进制产物（`.gitignore` 忽略 `dist/`、`build/`、`**/bin/`、`**/wasm/`、`.wrangler/`、`.wrangler-deploy-*.toml`）；写操作 AI Tool 必须声明 `"requiresApproval": true`。
5. **双 Go 模块与双运行时边界**：根 [`go.mod`](./go.mod)（含 [`go.sum`](./go.sum)）通过 `replace github.com/VerdorAI/VerdorDaemon => ../VerdorDaemon` 供 5 个官方 gRPC 插件复用公开契约；[`official/demo-wasm-plugin/go.mod`](./official/demo-wasm-plugin/go.mod) 保持独立零第三方依赖。边缘服务 [`worker/`](./worker/INITDEEP.md) 与门户 [`web/index.html`](./web/index.html) 同样坚持零外部依赖。
6. **双索引同步与 CI 发布流**：修改任意 `listing.json`、`manifest.json`、`OVERVIEW.md`、`SKILL.md`、`registry/categories.json` 或 `registry/advisories.json` 后，必须执行 `make build-index` 同步更新 [`registry/index.json`](./registry/index.json) 与 [`registry/verdor-market.index.json`](./registry/verdor-market.index.json)；CI（`ubuntu-latest`）在 PR 与 `master` 推送时执行全量校验、三端测试与 6 插件编译，合并 `master` 后由 `sync-publish.yml` 自动部署 Worker/D1 并执行 HMAC 签名快照同步。

## 反模式

- **手改 `registry/index.json` 或 `registry/verdor-market.index.json`**：手工编辑会导致排序、统计、`trustTier` 或 `manifestSha256` 与生成器漂移，使 `make check-index` 失败；必须通过 `make build-index` 生成。
- **把 `manifestSha256` 填进 `source.artifacts[].sha256`、复用跨平台哈希或拼接 `/releases/releases/`**：会被 `scripts/registry.py` 拦截，且违背供应链可验证原则。
- **在社区插件使用保留前缀、越权能力或放宽安全门禁**：将 `verdor-*` 用于 `community/`、混淆 `provides`/`uses` 方向、在远程 MCP 使用回环/内网地址或提交符号链接，均会在校验阶段被直接拦截。
- **向 `official/demo-wasm-plugin` 引入第三方依赖或反射 Protobuf 运行时**：会破坏单文件 WASM 独立无网构建与毫秒级冷启动。
- **在缺失同级 `../VerdorDaemon` 的环境下直接运行 `make test-go`**：根 [`go.mod`](./go.mod) 的本地 `replace` 指向兄弟目录 `../VerdorDaemon`，缺失时会无法解析 `pkg/pluginsdk`（CI 通过并排检出 `VerdorAI/VerdorDaemon` 解决）。
- **将生产 Cloudflare D1 UUID 硬编码提交进 `wrangler.toml`**：[`scripts/deploy-market.sh`](./scripts/deploy-market.sh) 强校验占位符 `00000000-0000-0000-0000-000000000000` 并在临时副本替换，改写占位符会破坏自动化发布。

## 调试路径

1. **清单、精选条目或索引一致性报错**：执行 `make validate` 定位具体违规文件与规则，对照 [`schemas/`](./schemas/manifest.schema.json) 与 [`scripts/INITDEEP.md`](./scripts/INITDEEP.md) 修复后运行 `make build-index && make check-index`。
2. **三端单元测试定位**：按失败类型拆分运行 `make test-registry`（Python 校验与 4 类安全门禁）、`make test-worker`（Node 22 Worker API 与 D1 对账）、`make test-go`（官方 Go 插件，需同级 `../VerdorDaemon`）。
3. **官方 WASM / gRPC 插件构建联调**：WASM 模板跑 `make build-wasm` 验证 `dist/demo-wasm-plugin/wasm/plugin.wasm`（完事 `make clean`）；gRPC 插件按 [`official/INITDEEP.md`](./official/INITDEEP.md) 使用 `CGO_ENABLED=0 go build` 编译并部署至 `~/.verdor/daemon/plugins/<plugin-id>/` 由 `VerdorDaemon` 拉起（直接命令行执行会因缺少 `EnvMagicCookie` 退出）。
4. **边缘市场发布与快照核对故障**：参照 [`worker/INITDEEP.md`](./worker/INITDEEP.md) 与 [`.github/workflows/sync-publish.yml`](./.github/workflows/sync-publish.yml) 逐项排查 GitHub Secrets/Variables（`CLOUDFLARE_ACCOUNT_ID`、`CLOUDFLARE_API_TOKEN`、`MARKET_D1_DATABASE_ID`、`VERDOR_MARKET_SYNC_SECRET`）、D1 迁移状态与 `/api/v1/snapshot` 对比结果。

## 引用

- [official 子系统知识索引](./official/INITDEEP.md) — 开发、测试、安全加固或编译官方 Go gRPC / WASM / MCP 插件与 `builtin-catalog` 时阅读
- [scripts 子系统知识索引](./scripts/INITDEEP.md) — 修改清单校验规则、4 类安全 PR 门禁、双索引生成或 Cloudflare 部署脚本时阅读
- [worker 子系统知识索引](./worker/INITDEEP.md) — 修改 `plugins.verdor.dev` Cloudflare Workers 边缘 API、`/bundles/*` R2 分发、D1 迁移或上游 Cron 同步时阅读
