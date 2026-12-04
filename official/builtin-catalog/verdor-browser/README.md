# `verdor-browser` · 宿主机共享浏览器（官方内置保留目录）

> **通道状态**：`builtin`（官方保留前缀 `verdor-*`，随 `VerdorDaemon` 内置提供，**不支持第三方覆盖或独立下载安装**）

## 能力定位

`verdor-browser` 是幽篁（Verdor）官方内置的宿主机共享浏览器能力：

- **零穿透 DOM 画面流**：通过 CDP Screencast 推送压缩画面帧并在客户端渲染为普通 DOM 视图，避免原生 `WebContentsView` 遮挡 `⌘K` 命令面板、悬浮卡片与右侧一分二 Sheet；
- **多端与 AI 共享同一实例**：`VerdorDesktop`、静态 Web 端、`VerdorMobile` 与 `AgentHarness` 协同观测并操作宿主机上的同一个浏览器会话；`VerdorCLI`（RustTUI）则呈现 URL、页面文本快照与 Console 报错摘要；
- **四档持久化隔离策略**：
  1. `ephemeral`：无痕临时，会话结束即清空；
  2. `isolated`（默认推荐）：独立存放于 `~/.verdor/daemon/plugin-data/verdor-browser/profiles/<name>/`；
  3. `scoped-import`：仅导入白名单域名的 Cookie/Storage；
  4. `attached-host`：经用户显式授权接入本机调试端口浏览器实例，全端顶栏常驻角标提示。

## 安全边界说明

依据开放插件规范（`spec/0005`），宿主机共享浏览器直接关联用户登录态与本地内网页面，因此**不纳入对外开放的 `Ability` 注册表**，第三方插件禁止申请或注册 `verdor-*` 保留前缀。
