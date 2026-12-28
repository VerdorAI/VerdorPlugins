# `linear-workbench` · Linear 工作台（官方插件）

对齐 `design/0014` 标准双档界面示范实现：

> **离线演示说明**：本插件当前为**离线演示参考插件**，用于展示双档 UI（iframe + SDUI 回退）、审批工具、斜杠命令与提及补全协议闭环——`update_issue_state` 仅在本地校验入参并触发 `host.ui_effect@v1` 视图刷新与模拟回执，`@linear:...` 提及补全与预览返回内置静态演示数据（`LIN-101` / `LIN-102`），**尚未发起真实 Linear GraphQL 外联请求**。`manifest.json` 中的 `network:api.linear.app` 与 `secret:linear_api_key` 为后续接入真实 Linear API 预留的最小权限声明。

- **Desktop / Web**：在 `Right Side` 挂载 `ui/index.html` 沙箱 `iframe`，支持 `sheet-on-select`（`0.65` 宽比）与主题 Token 自动同步；
- **Mobile / RustTUI**：通过 `mobileFallback: "declarative"` 与 `tuiFallback: "declarative"` 自动回退到跨端原生 SDUI 组件树；
- **LinkCard**：匹配 `https://linear.app/{workspace}/issue/{issueId}`；
- **AI 工具与提及**：暴露受人工审批保护的 `update_issue_state`（演示态回执）以及 `/linear-workbench:linear`、`@linear:...`（内置静态候选）。
