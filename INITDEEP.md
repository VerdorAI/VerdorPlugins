<!-- init-deep:synced@3e883b6 -->

# VerdorPlugins · 知识索引

## 概述

`VerdorPlugins` 是幽篁（Verdor）体系的官方插件市场、参考实现与社区插件注册表仓库（Go 1.26 + Python 3 零依赖校验器）。仓库采用「官方源码与内置能力目录（`official/`）+ 社区登记清单（`community/`）+ JSON Schema 与自动汇总索引（`schemas/`、`registry/index.json`）」混合结构，所有插件最终由 `VerdorDaemon` 单点加载执行。

## 目录结构

```text
VerdorPlugins/
├── official/                 # 官方插件源码与内置能力目录
│   ├── builtin-catalog/      # 官方保留内置能力说明（channel: builtin，installable: false）
│   │   └── verdor-browser/   # 宿主机共享浏览器目录说明（保留前缀 verdor-*）
│   ├── demo-grpc-plugin/     # 全能力 go-grpc-plugins 参考模板（含 doc.go 与 ui/index.html）
│   ├── demo-wasm-plugin/     # 独立 go.mod 的单文件 wasip1/wasm 沙箱参考模板
│   ├── github-bridge/        # GitHub Issue/PR/CI 协同 gRPC 插件
│   ├── linear-workbench/     # Linear 工作台 gRPC 插件（含 ui/index.html 受限 iframe 视图）
│   ├── docker-inspector/     # 本地 Docker 容器巡检 gRPC 插件（含 TUI Canvas）
│   └── mcp-filesystem/       # 受管 MCP filesystem 适配器插件清单
├── community/                # 社区插件登记清单（仅元数据与 README，含 3 类运行时示例）
│   ├── github-url-preview/   # WASM 链接卡片参考登记
│   ├── postgres-readonly-mcp/# MCP 协议适配器参考登记
│   └── obsidian-vault-notes/ # gRPC 独立子进程参考登记
├── schemas/                  # 清单与市场条目 JSON Schema（manifest / marketplace-entry / market-listing v1）
├── registry/                 # 分类定义、双区精选条目（mcps / skills）、上游白名单、安全通告与双总索引
│   ├── categories.json       # 有效分类集合
│   ├── upstream-sources.json # 上游只读同步白名单源声明
│   ├── advisories.json       # 安全通告与 yanked 撤回清单
│   ├── mcps/                 # 双区精选 MCP Server 条目（含受控 OVERVIEW.md）
│   ├── skills/               # 双区精选 Skill 条目（含受控 OVERVIEW.md 与 SKILL.md）
│   ├── index.json            # 兼容旧版的插件总索引（自动生成）
│   └── verdor-market.index.json # verdor-market.v1 双区市场快照索引（自动生成）
├── scripts/                  # 零外部依赖 Python 校验、4 条安全门禁与双索引生成器（registry.py / market_registry.py）
├── worker/                   # Cloudflare Workers 零依赖边缘只读 API、D1 迁移脚本与 node:test 单测
├── web/                      # 离线可用、零 CDN 双主题静态市场浏览门户（index.html）
├── wrangler.toml             # Cloudflare Workers + D1 + R2 + Cron 部署清单
├── .github/                  # self-hosted CI 校验工作流、签名发布工作流与 Issue/PR 模板
├── Makefile                  # validate / build-index / check-index / test / build-wasm / clean 入口
└── go.mod                    # 官方 gRPC 插件共用模块（replace => ../VerdorDaemon）
```

## 导航指南

| 任务 | 位置 | 说明 |
| --- | --- | --- |
| 校验全部清单或重生成总索引 | [`scripts/registry.py`](./scripts/registry.py) | 唯一校验与 `registry/index.json` 构建逻辑，对齐 `VerdorDaemon` |
| 查看插件清单字段与枚举约束 | [`schemas/manifest.schema.json`](./schemas/manifest.schema.json) | `schemaVersion: 1`、`runtime`、`abilities`、`rightSide`、`tools` 规范 |
| 查看市场登记元数据约束 | [`schemas/marketplace-entry.schema.json`](./schemas/marketplace-entry.schema.json) | `listing.json` 必填字段、`channel`、`source` 与平台枚举 |
| 增删插件分类标签 | [`registry/categories.json`](./registry/categories.json) | `validate_listing` 动态读取的有效 `categories` 集合 |
| 编写或参考全能力 gRPC 插件 | [`official/demo-grpc-plugin/main.go`](./official/demo-grpc-plugin/main.go) | 示范 7 项 `provides`、`HostClient` 回调与 `ui/index.html` 主题变量 |
| 编写零依赖 WASM 沙箱插件 | [`official/demo-wasm-plugin/main.go`](./official/demo-wasm-plugin/main.go) | `wasip1/wasm` 线性内存 ABI、无反射 Protobuf 编解码与 `host_http_fetch` |
| 新增社区插件登记 | [`CONTRIBUTING.md`](./CONTRIBUTING.md) | 目录规范、安全红线、PR 自查流程；示例见 [`community/README.md`](./community/README.md) |
| 调整 CI 校验与发版门禁 | [`.github/workflows/validate-registry.yml`](./.github/workflows/validate-registry.yml) | 在 `self-hosted` runner 执行 `validate`、`check-index`、`build-wasm` |

## 代码地图

| 模块 / 文件 | 职责与核心入口 | 备注 |
| --- | --- | --- |
| [`scripts/registry.py`](./scripts/registry.py) | `discover_plugin_dirs()`、`validate_manifest()`、`validate_listing()`、`build_index_document()` | 按 `builtin -> official -> community` 排序生成 `registry/index.json` 并计算 `manifestSha256` |
| [`official/demo-grpc-plugin/main.go`](./official/demo-grpc-plugin/main.go) | `demoGrpcPlugin` 实现 `ToolProvider`、`UIProvider`、`LinkCardProvider`、`BoardStatusProvider`、`TUICanvasProvider` | 附 [`doc.go`](./official/demo-grpc-plugin/doc.go) 说明与 [`ui/index.html`](./official/demo-grpc-plugin/ui/index.html) |
| [`official/demo-wasm-plugin/main.go`](./official/demo-wasm-plugin/main.go) | 导出 `verdor_alloc` / `verdor_free` 及工具/SDUI/LinkCard ABI，导入 `verdor.host_http_fetch` | 拥有独立零依赖 [`go.mod`](./official/demo-wasm-plugin/go.mod)（`//go:build wasm`） |
| [`official/github-bridge/main.go`](./official/github-bridge/main.go) | `githubBridge`：GitHub Issue/PR 卡片与受审批评论工具 | 通过 `pluginsdk` 调用 `host.http@v1` / `host.secret@v1` |
| [`official/linear-workbench/main.go`](./official/linear-workbench/main.go) | `linearWorkbench`：Linear Issue 状态工具与 `uiMode: "html"` 看板 | 配套 [`ui/index.html`](./official/linear-workbench/ui/index.html) |
| [`official/docker-inspector/main.go`](./official/docker-inspector/main.go) | `dockerInspector`：`docker ps` 巡检、TUI 差分渲染与受审批重启工具 | 调用宿主机 `docker` CLI |
| [`official/mcp-filesystem/manifest.json`](./official/mcp-filesystem/manifest.json) | `runtime.kind: "mcp"` 映射受管 `mcpServer: "filesystem"` | 无 Go 源码，纯清单声明 |
| [`official/builtin-catalog/verdor-browser/listing.json`](./official/builtin-catalog/verdor-browser/listing.json) | 保留通道内置能力目录条目（`channel: "builtin"`、`installable: false`） | 对应 [`manifest.json`](./official/builtin-catalog/verdor-browser/manifest.json) |

## 常用命令

```bash
# 1. 校验所有 builtin / official / community 插件的 listing.json、manifest.json 与安全约束
make validate

# 2. 重新生成 registry/index.json（新增/修改插件元数据后必跑）
make build-index

# 3. CI 同款索引一致性校验（不落盘修改，不一致返回非零）
make check-index

# 4. 零外部依赖编译官方 WASM 沙箱参考插件至 dist/demo-wasm-plugin/plugin.wasm
make build-wasm

# 5. 清理构建产物 dist/
make clean
```

## 约定

1. **ID 与通道隔离**：`id` 必须匹配 `^[a-z][a-z0-9-]{1,47}$` 且与目录名、`listing.json`、`manifest.json` 一致；官方保留前缀 `verdor-*`、`core-*`、`builtin-*`、`system-*` 仅允许在 `official/builtin-catalog/`（`channel: "builtin"` 且 `installable: false`）使用。
2. **Ability 方向与权限边界**：`abilities.provides` 仅限 `ai.tools@v1`、`ui.right_side@v1`、`ui.sdui@v1`、`ui.iframe@v1`、`ui.tui_canvas@v1`、`link.card@v1`、`board.status@v1`；`abilities.uses` 仅限 `host.http@v1`、`host.secret@v1`、`host.session@v1`、`host.ui_effect@v1`；`runtime.minHostProtocol` 上限为 `1`。
3. **HTML 视图与 Right Side 规范**：`rightSide.uiMode == "html"` 时 `entry` 须为插件目录内安全相对路径（`monorepo` 类型插件会强校验文件存在）；`rightSide.sheet.defaultWidthRatio` 须处于 `[0.45, 0.80]`；HTML 页面须消费宿主注入语义化 CSS Token（`--background`、`--primary`、`--verdor-ease` 等）。
4. **安全与文件卫生**：仓库内禁止提交任何符号链接、硬编码凭据或闭源二进制产物（`.gitignore` 忽略 `dist/`、`**/bin/`、`**/wasm/`）；写操作 AI Tool 必须设置 `"requiresApproval": true`。
5. **双 Go 模块分工**：根目录 [`go.mod`](./go.mod) 通过 `replace github.com/VerdorAI/VerdorDaemon => ../VerdorDaemon` 供各官方 `grpc` 插件复用 `pkg/pluginsdk` 与 `gen/verdor/plugin/v1`；[`official/demo-wasm-plugin/go.mod`](./official/demo-wasm-plugin/go.mod) 刻意保持零第三方依赖以便独立无网络构建 WASM。
6. **索引同步与版本控制**：修改任意 `listing.json`、`manifest.json` 或 [`registry/categories.json`](./registry/categories.json) 后，必须同步重新生成 [`registry/index.json`](./registry/index.json)，否则 `make check-index` 与 CI 将失败。

## 反模式

- **手改 `registry/index.json`**：手工编辑会导致字段排序、统计计数或 `manifestSha256` 与 `scripts/registry.py` 计算结果漂移，应始终通过 `make build-index` 生成。
- **在社区插件使用保留前缀或越权能力**：将 `verdor-*` 用于 `community/` 或把 `host.*` 写入 `provides` 会被 `validate_manifest()` 直接拦截。
- **向 `official/demo-wasm-plugin` 引入大型依赖或 `google.golang.org/protobuf` 反射运行时**：会破坏单文件 WASM 独立构建与毫秒级冷启动，且违反零反射 Protobuf 约束。
- **使用相对逃逸路径或符号链接**：`runtime.entrypoint` 或 `rightSide.entry` 包含 `..`、绝对路径，或在插件目录放置 symlink，均会在 `scripts/registry.py` 校验阶段失败。
- **在仓库根目录直接跑无本地 `VerdorDaemon` 的 `go vet`/`go build`**：根模块未携带 `go.sum` 且强依赖兄弟目录 `../VerdorDaemon`，在无同级 `VerdorDaemon` 源码或未配合 `go.work` / `go mod tidy` 时会报 `missing go.sum entry`。

## 调试路径

1. **插件清单 / 市场索引报错**：先运行 `make validate` 定位具体 `<channel>/<plugin-id>` 的字段错误，对照 [`schemas/manifest.schema.json`](./schemas/manifest.schema.json) 与 [`schemas/marketplace-entry.schema.json`](./schemas/marketplace-entry.schema.json) 修复，再跑 `make build-index && make check-index`。
2. **WASM 模板编译失败**：进入根目录运行 `make build-wasm`（等价于在 `official/demo-wasm-plugin` 下执行 `GOOS=wasip1 GOARCH=wasm go build -buildmode=c-shared`），检查是否误删 `//go:build wasm` 或引入非 WASI 兼容包；验证后用 `make clean` 清理 `dist/`。
3. **官方 gRPC 插件本地编译调试**：确认同级目录存在 `../VerdorDaemon`（与根 [`go.mod`](./go.mod) `replace` 对齐），按插件 `README.md` 编译至 `~/.verdor/daemon/plugins/<plugin-id>/bin/plugin-server` 后由 `VerdorDaemon` 注入 `EnvMagicCookie` 拉起（直接命令行运行会因缺少握手 Cookie 退出）。
