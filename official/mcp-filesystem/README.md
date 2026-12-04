# `mcp-filesystem` · 受控工作区 MCP 桥接（官方插件）

演示如何通过 `runtime.kind = "mcp"` 将既有的标准 MCP Server 接入幽篁（Verdor）插件权限体系与 `plugin__<id>__<tool>` 命名空间：

- 无需编写 Go 或 WASM 二进制，仅需在 `~/.verdor/daemon/settings.json` 的 `mcp_servers` 中配置名称为 `filesystem` 的受管 MCP 服务；
- 写入类工具 `write_file` 标记 `requiresApproval: true`，接入守护侧统一的 HITL 审批门禁。
