# `obsidian-vault-notes` · Obsidian 笔记库协同（社区示例）

> 类型：社区 `go-grpc-plugins` 跨端 SDUI 登记示例

## 能力亮点

- 使用纯声明式 `ui.sdui@v1`（`uiMode: "declarative"`），无需额外前端代码即可同时在 Desktop、Web、Mobile 与 RustTUI 渲染；
- 支持 `search_notes`（只读）与 `append_daily_note`（声明 `requiresApproval: true`）；
- 通过 `host.session@v1` 支持从右侧笔记卡片一键将引用插入对话输入框。
