<!-- init-deep:synced@031fcfe -->

# VerdorPlugins

幽篁（Verdor）官方插件市场、内置能力目录、参考插件源码（Go gRPC / wazero WASM / MCP）、社区插件注册表及 `plugins.verdor.dev` 双区边缘市场（Cloudflare Workers + D1/R2 + 零 CDN 门户），使用零依赖 Python 校验器与安全门禁维护双索引。

## 工作前

- 遵守插件 ID（`^[a-z][a-z0-9-]{1,47}$`、保留前缀 `verdor-*`/`core-*`/`builtin-*`/`system-*` 仅限 `builtin`；双区精选条目 `<namespace>/<slug>`）、Ability 方向（`provides`/`uses` 白名单）、权限最小化（写操作工具 `requiresApproval: true`）与禁止符号链接/硬编码凭据/伪造压缩包 `sha256` 规范；修改任意 `listing.json`、`manifest.json`、`OVERVIEW.md`、`SKILL.md`、`registry/categories.json` 或 `registry/advisories.json` 后必须同步重建 [`registry/index.json`](./registry/index.json) 与 [`registry/verdor-market.index.json`](./registry/verdor-market.index.json)。
- 根目录 [`go.mod`](./go.mod) 通过 `replace` 指向同级 `../VerdorDaemon`；[`official/demo-wasm-plugin/go.mod`](./official/demo-wasm-plugin/go.mod) 维护独立零依赖模块（禁止引入外部依赖或反射 Protobuf 运行时）。
- `worker/` 保持零外部依赖 ESM、`/api/*` 与 `/bundles/*` 禁止回退静态 SPA；[`wrangler.toml`](./wrangler.toml) 保留全零 D1 占位 `database_id`（发布时由 [`scripts/deploy-market.sh`](./scripts/deploy-market.sh) 在临时副本注入）。
- 常用校验：`make validate`、`make build-index`、`make check-index`、`make test`（`test-registry` / `test-worker` / `test-go`）、`make build-wasm`（构建后可用 `make clean` 清理 `dist/`）。

## 按需阅读

- 初次了解全仓目录、代码地图、校验约束与调试路径：[项目知识索引](./INITDEEP.md)。进入子系统时按需读取对应 `INITDEEP.md`（[official](./official/INITDEEP.md) / [scripts](./scripts/INITDEEP.md) / [worker](./worker/INITDEEP.md)）。
- 了解上架提交流程、安全底线与分类示例：[贡献指南](./CONTRIBUTING.md) · [安全策略](./SECURITY.md) · [官方目录说明](./official/README.md) · [社区目录说明](./community/README.md)。
