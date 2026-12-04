# 社区插件注册区（Community）

本目录登记由社区开发者贡献并通过基础格式与安全边界校验的第三方插件。

## 登记示例

本仓库预置了三种典型运行形态的社区登记示例，供新插件上架时直接参照：

1. [`github-url-preview`](./github-url-preview/) — `wasm` 单文件零信任沙箱插件（`link.card@v1` + `host.http@v1`）
2. [`postgres-readonly-mcp`](./postgres-readonly-mcp/) — `mcp` 协议适配器插件（`ai.tools@v1` + `ui.right_side@v1` + `ui.sdui@v1`）
3. [`obsidian-vault-notes`](./obsidian-vault-notes/) — `grpc` 独立子进程插件（`ai.tools@v1` + `ui.right_side@v1` + `ui.sdui@v1` + `link.card@v1`）

> 提交新社区插件前，请先阅读仓库根目录的 [`CONTRIBUTING.md`](../CONTRIBUTING.md) 并运行 `make validate`。
