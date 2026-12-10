# VerdorPlugins

幽篁（Verdor）官方插件市场、内置能力目录、参考插件源码（Go gRPC / wazero WASM / MCP）与社区插件注册表，使用零依赖 Python 校验器维护市场索引。

## 工作前

- 遵守插件 ID（`^[a-z][a-z0-9-]{1,47}$`、保留前缀 `verdor-*`/`core-*`/`builtin-*`/`system-*` 仅限 `builtin`）、Ability 方向（`provides`/`uses` 白名单）、权限最小化（写操作工具 `requiresApproval: true`）与禁止符号链接/硬编码凭据规范；修改任何 `listing.json`、`manifest.json` 或 `registry/categories.json` 后必须同步重建 [`registry/index.json`](./registry/index.json)。
- 根目录 `go.mod` 通过 `replace` 指向同级 `../VerdorDaemon`；`official/demo-wasm-plugin` 维护独立零依赖 `go.mod`（禁止引入外部依赖或反射 Protobuf 运行时）。
- 常用校验：`make validate`、`make build-index`、`make check-index`、`make build-wasm`（构建后可用 `make clean` 清理 `dist/`）。

## 按需阅读

- 初次了解全仓目录、代码地图、校验约束与调试路径：[项目知识索引](./INITDEEP.md)。
- 了解上架提交流程、安全底线与分类示例：[贡献指南](./CONTRIBUTING.md) · [安全策略](./SECURITY.md) · [官方目录说明](./official/README.md) · [社区目录说明](./community/README.md)。
