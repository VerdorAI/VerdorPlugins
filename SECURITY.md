# 安全策略（Security Policy）

**简体中文** · [English](./SECURITY.en.md)

**幽篁（Verdor）插件市场（VerdorPlugins）** 遵循 **Default-Deny（默认拒绝）**、**零信任沙箱** 与 **最小权限声明** 基线，严防恶意插件窃取 `~/.verdor/daemon/auth.json`、模型密钥或利用宿主发起 SSRF 攻击。

## 插件市场安全底线

1. **保留前缀隔离**：`verdor-*`、`core-*`、`builtin-*`、`system-*` 仅限官方内置通道（`channel: "builtin"`）展示，严禁任何社区插件或第三方登记条目使用；
2. **禁止原生 `.so` 与高危系统能力越权**：拒绝 Go `.so`、客户端下发 `.wasm`、跳过 `manifest.json` 权限白名单的行为，以及第三方声明宿主机共享浏览器（CDP）等内部能力；
3. **凭据与网络受控代理**：插件如需访问网络或凭据，必须显式声明 `host.http@v1` + `network:<host>` 或 `host.secret@v1` + `secret:<key>`，由 `VerdorDaemon` 统一校验代理执行；
4. **供应链可验证**：登记的外部社区插件必须提供公开源码仓库、版本号与校验指纹（SHA-256），禁止提交混淆二进制或无源码闭源黑盒到 `community/`；
5. **UI 主题与沙箱边界**：`ui.iframe@v1` 静态页面在 `<iframe sandbox="allow-scripts">` 中运行，禁止外链追踪脚本或强行覆盖宿主全局主题。

## 如何负责任地报告安全漏洞或恶意插件

如果你在本仓库登记的插件中发现恶意代码、权限绕过、SSRF、路径穿越、XSS 或供应链投毒风险，**请勿在公开 Issue 中披露利用细节**。

请通过以下私密渠道联系我们：

1. **GitHub Security Advisories（推荐）**：在 [VerdorPlugins Security 页面](https://github.com/VerdorAI/VerdorPlugins/security/advisories/new) 发起私密报告；
2. **安全响应邮箱**：发送详情至 <gm@x-lf.cn>（邮件主题建议以 `[VerdorPlugins Security]` 开头）。

我们将在 **72 小时内** 确认收到报告，核实后对高危问题插件执行下架/标记撤回（`yanked`）并同步安全公告。
