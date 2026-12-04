# `demo-grpc-plugin` · 官方 `go-grpc-plugins` 全能力参考模板

同步自 `VerdorDaemon/examples/plugins/demo-grpc-plugin`，用于示范外部独立子进程插件如何通过 `pluginsdk` 接入幽篁（Verdor）全部开放能力：

- **AI 工具（`ai.tools@v1`）**：`list_tasks`（只读）与 `create_task`（声明 `requiresApproval: true`，并经 `HostClient.EmitUiEffect` 推送 `ViewPatch` 与切页）；
- **Right Side 面板与 SDUI（`ui.right_side@v1` + `ui.sdui@v1`）**：支持 `sheet-on-select`（`0.65` 宽比）与 `(layout_hash, data_rev)` 增量协商；
- **沙箱静态前端（`ui.iframe@v1`）**：`ui/index.html` 响应宿主注入的日和/墨竹主题 CSS 变量及动效 Token，支持 `composeQuote`；
- **RustTUI 字符画布（`ui.tui_canvas@v1`）**：支持 `dirty_rows` 行级差分刷新；
- **LinkCard 与看板状态（`link.card@v1` + `board.status@v1`）**：解析 `https://demo.verdor.dev/tasks/{taskId}` 并向实况看板上报开放任务数。

## 构建与本地安装

```bash
CGO_ENABLED=0 go build -o ~/.verdor/daemon/plugins/demo-grpc-plugin/bin/plugin-server ./official/demo-grpc-plugin
cp official/demo-grpc-plugin/manifest.json ~/.verdor/daemon/plugins/demo-grpc-plugin/
cp -R official/demo-grpc-plugin/ui ~/.verdor/daemon/plugins/demo-grpc-plugin/
```
