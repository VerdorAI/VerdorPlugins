<!-- init-deep:synced@031fcfe -->

# official · 知识索引

## 概述

`official/` 承载幽篁（Verdor）官方维护的全部参考插件源码与系统内置能力目录：包括 5 个复用根目录 `go.mod` 的 Go 1.26 gRPC 插件、1 个独立零依赖 `wasip1/wasm` 沙箱模板、1 个受管 MCP 适配器清单以及保留前缀的内置能力说明目录（`builtin-catalog/`）。所有插件最终由 `VerdorDaemon` 单点托管拉起。

## 目录结构

```text
official/
├── README.md                     # 官方目录分类说明
├── builtin-catalog/              # 官方保留内置能力说明（channel: builtin，installable: false）
│   └── verdor-browser/           # 宿主机共享浏览器目录条目（保留前缀 verdor-*）
├── demo-diagram/                 # 开放产物类型 artifact.type@v1 + host.artifact@v1 最小示例
│   ├── cmd/plugin-server/        # doc.go、main.go（demoDiagramPlugin）、main_test.go
│   └── references/               # 渐进披露 Mermaid 语法参考（flowchart.md / sequence.md）
├── demo-grpc-plugin/             # 全能力 go-grpc-plugins 参考模板（含 doc.go 与 ui/index.html）
├── demo-wasm-plugin/             # 独立零依赖 go.mod 的 wasip1/wasm 沙箱模板（doc.go / main.go）
├── github-bridge/                # GitHub Issue/PR/CI + host.git@v1 协同插件（含 main_test.go）
├── linear-workbench/             # Linear 工作台插件（含 ui/index.html、slash/mention 与会话回读）
├── docker-inspector/             # 本地 Docker 容器巡检插件（含 TUI Canvas 与 main_test.go）
└── mcp-filesystem/               # 受管 MCP filesystem 适配器纯清单声明
```

## 导航指南

| 任务 | 位置 | 说明 |
| --- | --- | --- |
| 参考开放产物类型与 Unary Blob 分片读写 | [`demo-diagram/cmd/plugin-server/main.go`](./demo-diagram/cmd/plugin-server/main.go) | `demoDiagramPlugin` 实现 `artifact.type@v1` 五大回调与 `ui.sdui@v1` 预览，附 [`main_test.go`](./demo-diagram/cmd/plugin-server/main_test.go) |
| 参考全能力 gRPC 插件与热更新 ViewPatch | [`demo-grpc-plugin/main.go`](./demo-grpc-plugin/main.go) | `demoGrpcPlugin` 实现 8 项 `provides`（含 `command.slash@v1`）与 5 项 `uses`，附 [`ui/index.html`](./demo-grpc-plugin/ui/index.html) |
| 参考零依赖 `wasip1/wasm` 线性内存 ABI | [`demo-wasm-plugin/main.go`](./demo-wasm-plugin/main.go) | 4 个 `//go:wasmimport verdor` 导入、9 个 `//go:wasmexport` 导出与零反射 Protobuf 编解码 |
| 扩展 GitHub 协同与本地 Git 巡检 | [`github-bridge/main.go`](./github-bridge/main.go) | `githubBridge` 实现 `git.commit_message@v1`、`validateGitHubSlug` 与 `url.PathEscape` 防穿越，附 [`main_test.go`](./github-bridge/main_test.go) |
| 参考受限 iframe 工作台、斜杠命令与提及补全 | [`linear-workbench/main.go`](./linear-workbench/main.go) | `linearWorkbench` 实现 `ui.iframe@v1`、`command.slash@v1`、`context.mention@v1` 与 [`ui/index.html`](./linear-workbench/ui/index.html) |
| 参考本机 CLI 封装与 TUI 差分脏行渲染 | [`docker-inspector/main.go`](./docker-inspector/main.go) | `dockerInspector` 实现 `RenderTui` 差分帧、`validateContainerName` 参数加固，附 [`main_test.go`](./docker-inspector/main_test.go) |
| 查看纯 MCP 适配器清单写法 | [`mcp-filesystem/manifest.json`](./mcp-filesystem/manifest.json) | `runtime.kind: "mcp"` 映射受管 `mcpServer: "filesystem"` |
| 查看官方保留内置能力登记范式 | [`builtin-catalog/verdor-browser/listing.json`](./builtin-catalog/verdor-browser/listing.json) | `channel: "builtin"`、`installable: false`、`source.type: "builtin"` |

## 约定

1. **双 Go 模块隔离与依赖边界**：
   - 5 个官方 gRPC 插件（`demo-diagram`、`demo-grpc-plugin`、`github-bridge`、`linear-workbench`、`docker-inspector`）共用仓库根 [`go.mod`](../go.mod)，通过 `replace github.com/VerdorAI/VerdorDaemon => ../VerdorDaemon` 仅依赖公开包 `pkg/pluginsdk` 与 `gen/verdor/plugin/v1`，禁止引入 `VerdorDaemon/internal/*`；
   - [`demo-wasm-plugin/go.mod`](./demo-wasm-plugin/go.mod) 独立声明且保持零第三方依赖，源文件首行保留 `//go:build wasm`，严禁引入 `google.golang.org/protobuf` 等反射运行时。
2. **目录结构与清单强校验**：
   - 所有 `official/<plugin-id>/` 条目为 `source.type: "monorepo"`，因此 [`scripts/registry.py`](../scripts/registry.py) 会强制核验本地文件存在：`README.md`、`listing.json`、`manifest.json`，以及清单中引用的 `rightSide.entry`、`artifactTypes[].references[].path`、`icon`、`skillDirs` 等常规文件/目录（禁止符号链接与 `..` 逃逸）；
   - 官方保留前缀（`verdor-*`、`core-*`、`builtin-*`、`system-*`）仅限 `builtin-catalog/` 下的内置目录使用。
3. **输入安全与子进程加固**：
   - 外部 URL 路径参数必须经过标识符白名单校验并转义（参考 `github-bridge` 的 `validateGitHubSlug` + `url.PathEscape`）；
   - 调用宿主机 CLI 时必须白名单校验参数、拒绝前导 `-` 并在位置参数前补齐 `--` 分隔符（参考 `docker-inspector` 的 `validateContainerName`）；
   - WASM 线协议解码必须采用无符号边界运算防止畸形 Uvarint 导致整数溢出或切片越界；
   - 写操作工具（如 `create_task`、`comment_issue`、`update_issue_state`、`restart_container`、`write_file`）一律声明 `"requiresApproval": true`。
4. **生命周期、事件订阅与主题消费**：
   - gRPC 插件通过 `pluginsdk.Serve` 启动并在 `OnHandshake` 中声明所需事件域（如 `events:turn`、`events:workspace`、`events:delivery`），订阅降级时通过 `host.Storage().EmitLog` 记录告警而不阻断握手；
   - HTML iframe 视图（`demo-grpc-plugin/ui/index.html`、`linear-workbench/ui/index.html`）仅消费宿主注入的语义化 CSS Token，不硬编码固定明暗色值；
   - `demo-diagram` 的 `artifact.type@v1` 坚持全 Unary `host.artifact@v1` 分片读写与 `camelCase` 清单字段 `artifactTypes[]`。

## 反模式

- **命令行直接执行编译出的 gRPC 插件二进制**：`pluginsdk.Serve` 强制校验 `VerdorDaemon` 注入的 `EnvMagicCookie` 握手凭据，手工直接运行会立即非零退出。
- **在 `demo-wasm-plugin` 中引入第三方依赖或删掉 `//go:build wasm`**：会破坏独立无网 WASM 编译（`make build-wasm`）或导致根 `go vet ./...` / `go test ./...` 误扫 WASM 源码。
- **把未校验的用户参数直接拼进宿主机 URL 或 `exec.Command`**：会导致宿主令牌被跨端点挟持（GitHub API 路径穿越）或 CLI 选项注入（如容器名 `-t`）。
- **在 `artifactTypes` 中使用 `snake_case`（`artifact_types`）或覆盖内置 `document`/`web`**：会被校验器直接拒绝。
- **提交编译产物 `bin/`、`wasm/` 或在 `references/` 放置符号链接**：`.gitignore` 已忽略二进制产物目录，且符号链接会触发 `make validate` 失败。

## 调试路径

1. **运行全部官方 Go 插件静态检查与单元测试**（需同级存在 `../VerdorDaemon`）：
   ```bash
   make test-go
   # 或定向调试单个插件
   go test -v ./official/demo-diagram/... ./official/github-bridge/... ./official/docker-inspector/...
   ```
2. **本地交叉验证 5 个官方 gRPC 插件全量纯 Go 编译**（与 [`.github/workflows/validate-registry.yml`](../.github/workflows/validate-registry.yml) 保持一致）：
   ```bash
   mkdir -p dist/bin
   CGO_ENABLED=0 go build -o dist/bin/demo-diagram ./official/demo-diagram/cmd/plugin-server
   CGO_ENABLED=0 go build -o dist/bin/demo-grpc-plugin ./official/demo-grpc-plugin
   CGO_ENABLED=0 go build -o dist/bin/docker-inspector ./official/docker-inspector
   CGO_ENABLED=0 go build -o dist/bin/github-bridge ./official/github-bridge
   CGO_ENABLED=0 go build -o dist/bin/linear-workbench ./official/linear-workbench
   make clean
   ```
3. **验证官方 WASM 模板编译**：运行 `make build-wasm`，确认产物生成于 `dist/demo-wasm-plugin/wasm/plugin.wasm`；若失败，重点排查 `official/demo-wasm-plugin/main.go` 是否误引入非 `wasip1` 兼容标准库或破坏 `//go:wasmexport` 签名；验证完毕后运行 `make clean`。
4. **本地接入 `VerdorDaemon` 联调**：将编译后的 `plugin-server` 或 `plugin.wasm`、对应 `manifest.json` 以及所需静态资源（`ui/` 或 `references/`）复制至 `~/.verdor/daemon/plugins/<plugin-id>/`，由 `VerdorDaemon` 托管拉起并观察守护进程插件日志。
