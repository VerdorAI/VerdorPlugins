<!-- 请根据变更类型选择对应模板（可在创建 PR URL 后附加 ?template=<文件名>）： -->
<!-- - 缺陷修复 / Bugfix (中文): ?template=bugfix.md -->
<!-- - Bugfix (English): ?template=bugfix.en.md -->
<!-- - 特性合入 / Feature (中文，核心审定分支): ?template=feature.md -->
<!-- - Feature (English, core-approved branch): ?template=feature.en.md -->
<!-- 若为社区插件上架，请直接填写下方插件上架模板 -->

> **PR 协作政策提示 / PR Policy Notice**: Verdor 当前主体完善阶段暂缓接收外部 PR；待主体完善后开放社区插件上架与 `Fix` 快速补丁 PR（官方插件与市场基础设施新特性请先提交 Feature Issue 审定，详见 [CONTRIBUTING.md](../CONTRIBUTING.md) / [CONTRIBUTING.en.md](../CONTRIBUTING.en.md)）。

## 变更说明 / Summary

<!-- 简述本次新增插件、版本更新、补丁修复或市场规范修订的内容 -->

## 插件信息（若为上架或更新） / Plugin Metadata (If Listing or Updating)

- 插件 ID / Plugin ID：
- 所属通道 / Channel（`official` / `community`）：
- 运行时形态 / Runtime（`grpc` / `wasm` / `mcp` / `assets`）：
- 仓库地址 / Repository URL：

## 提交前自查 / Pre-Submission Checklist

- [ ] 插件 ID 为小写 `kebab-case`，未使用 `verdor-*` / `core-*` / `builtin-*` / `system-*` 保留前缀
- [ ] 已声明最小必要的 `abilities` 与 `permissions`，写操作工具已标记 `requiresApproval: true`
- [ ] 未包含任何符号链接、硬编码暗黑/亮色固定色值、明文凭据或本机绝对路径
- [ ] 已在本地执行 `make validate && make build-index && make check-index && make test` 并同步更新双索引（`registry/index.json` 与 `registry/verdor-market.index.json`）
