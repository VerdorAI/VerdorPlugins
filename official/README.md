# 官方自有插件与内置能力目录（Official）

本目录包含幽篁（Verdor）官方团队维护的两类内容：

1. **内置能力目录（[`builtin-catalog/`](./builtin-catalog/)）**：
   - 使用官方保留前缀（`verdor-*`、`core-*`、`builtin-*`、`system-*`），随 `VerdorDaemon` 内部通道注册；
   - 在市场中以 `channel: "builtin"`、`installable: false` 登记，用于统一目录检索、权限说明与文档指引，**不提供第三方下载覆盖**。
2. **官方自有插件与参考模板（`official/<plugin-id>/`）**：
   - **参考模板**：`demo-grpc-plugin`、`demo-wasm-plugin` 与 `demo-diagram` 分别示范全能力 `go-grpc-plugins`、`wazero` 零信任 WASM 沙箱与 `artifact.type@v1` 自定义产物类型插件写法；
   - **官方实用插件**：`github-bridge`、`linear-workbench`、`docker-inspector`、`mcp-filesystem`，提供开箱即用的主流研发工具协同骨架与规范清单。
