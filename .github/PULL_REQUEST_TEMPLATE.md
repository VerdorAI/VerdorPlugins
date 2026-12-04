## 变更说明

<!-- 简述本次新增插件、版本更新或市场规范修订的内容 -->

## 插件信息（若为上架或更新）

- 插件 ID：
- 所属通道（`official` / `community`）：
- 运行时形态（`grpc` / `wasm` / `mcp`）：
- 仓库地址：

## 提交前自查

- [ ] 插件 ID 为小写 `kebab-case`，未使用 `verdor-*` / `core-*` / `builtin-*` / `system-*` 保留前缀
- [ ] 已声明最小必要的 `abilities` 与 `permissions`，写操作工具已标记 `requiresApproval: true`
- [ ] 未包含任何符号链接、硬编码暗黑/亮色固定色值或真实密钥凭据
- [ ] 已在本地执行 `make validate` 与 `make build-index` 并同步更新 `registry/index.json`
