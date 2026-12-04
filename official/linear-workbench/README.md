# `linear-workbench` · Linear 工作台（官方插件）

对齐 `design/0014` 标准双档界面示范实现：

- **Desktop / Web**：在 `Right Side` 挂载 `ui/index.html` 沙箱 `iframe`，支持 `sheet-on-select`（`0.65` 宽比）与主题 Token 自动同步；
- **Mobile / RustTUI**：通过 `mobileFallback: "declarative"` 与 `tuiFallback: "declarative"` 自动回退到跨端原生 SDUI 组件树；
- **LinkCard**：匹配 `https://linear.app/{workspace}/issue/{issueId}`；
- **AI 工具**：暴露受人工审批保护的 `update_issue_state`。
