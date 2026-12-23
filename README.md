<h1 align="center">幽篁插件市场 · VerdorPlugins</h1>

<p align="center">
  <strong>幽篁（Verdor）官方自有插件、内置能力目录与社区插件注册表</strong>
</p>

<p align="center">
  <a href="#官方内置能力目录builtin">内置能力目录</a> ·
  <a href="#官方自有与参考插件official">官方自有插件</a> ·
  <a href="#社区插件登记community">社区插件</a> ·
  <a href="./CONTRIBUTING.md">上架投稿指南</a> ·
  <a href="./SECURITY.md">安全策略</a>
</p>

---

## 关于本仓库

`VerdorAI/VerdorPlugins` 是 **幽篁（Verdor，`verdor.dev`）** 的官方插件市场与注册表仓库，统一承载两类生态资产：

1. **官方自有插件与内置能力目录（[`official/`](./official/)）**：
   - **参考开发模板**：随 `VerdorDaemon` 开放插件契约同步维护的 `go-grpc-plugins`（独立子进程）与 `wazero`（纯 Go 单文件 WASM 沙箱）端到端参考模板；
   - **官方实用扩展**：覆盖 GitHub 协同、Linear 工作台、本地 Docker 巡检与受控 MCP 桥接的官方插件源码与清单；
   - **官方内置能力目录（[`official/builtin-catalog/`](./official/builtin-catalog/)）**：登记采用 `verdor-*` 官方保留前缀的系统级内置能力（如宿主机共享浏览器 `verdor-browser`），仅供目录检索与能力说明，不开放第三方下载覆盖。
2. **社区插件注册表（[`community/`](./community/)）**：
   - 登记经清单校验与安全边界核验的社区第三方插件（支持 `grpc`、`wasm`、`mcp` 三种运行时形态），通过 CI 自动校验生成统一索引 [`registry/index.json`](./registry/index.json)。

---

## 插件目录总览

> 完整结构化数据由 [`scripts/registry.py`](./scripts/registry.py) 自动校验并汇总至 [`registry/index.json`](./registry/index.json)。

### 官方内置能力目录（Builtin）

| 插件 ID | 名称 | 说明 | 通道 | 文档 |
| --- | --- | --- | --- | --- |
| `verdor-browser` | 宿主机共享浏览器 | 基于 CDP/Playwright 的零穿透同屏协同浏览器（支持四档持久化隔离，内置于守护进程） | `builtin`（保留） | [查看](./official/builtin-catalog/verdor-browser/README.md) |

### 官方自有与参考插件（Official）

| 插件 ID | 名称 | 运行时 | 开放能力（Provides） | 分类 | 文档 |
| --- | --- | --- | --- | --- | --- |
| `demo-diagram` | 流程图产物（Mermaid 示例） | `grpc` | `artifact.type@v1`, `ui.sdui@v1` | `template`, `productivity` | [查看](./official/demo-diagram/README.md) |
| `demo-grpc-plugin` | Verdor Demo Workbench (gRPC) | `grpc` | `ai.tools@v1`, `ui.right_side@v1`, `ui.sdui@v1`, `ui.iframe@v1`, `ui.tui_canvas@v1`, `link.card@v1`, `board.status@v1` | `template` | [查看](./official/demo-grpc-plugin/README.md) |
| `demo-wasm-plugin` | Verdor Demo Sandbox (WASM) | `wasm` | `ai.tools@v1`, `ui.right_side@v1`, `ui.sdui@v1`, `link.card@v1` | `template`, `sandbox` | [查看](./official/demo-wasm-plugin/README.md) |
| `github-bridge` | GitHub 协同桥 | `grpc` | `ai.tools@v1`, `ui.right_side@v1`, `ui.sdui@v1`, `link.card@v1`, `board.status@v1` | `developer-tools` | [查看](./official/github-bridge/README.md) |
| `linear-workbench` | Linear 工作台 | `grpc` | `ai.tools@v1`, `ui.right_side@v1`, `ui.sdui@v1`, `ui.iframe@v1`, `link.card@v1` | `productivity` | [查看](./official/linear-workbench/README.md) |
| `docker-inspector` | Docker 容器巡检 | `grpc` | `ai.tools@v1`, `ui.right_side@v1`, `ui.sdui@v1`, `ui.tui_canvas@v1`, `board.status@v1` | `devops` | [查看](./official/docker-inspector/README.md) |
| `mcp-filesystem` | 受控工作区 MCP 桥接 | `mcp` | `ai.tools@v1` | `mcp` | [查看](./official/mcp-filesystem/README.md) |

### 社区插件登记（Community）

| 插件 ID | 名称 | 运行时 | 开放能力（Provides） | 分类 | 文档 |
| --- | --- | --- | --- | --- | --- |
| `github-url-preview` | 开源仓库链接卡片增强 | `wasm` | `link.card@v1` | `sandbox`, `developer-tools` | [查看](./community/github-url-preview/README.md) |
| `postgres-readonly-mcp` | PostgreSQL 只读查询助手 | `mcp` | `ai.tools@v1`, `ui.right_side@v1`, `ui.sdui@v1` | `mcp`, `database` | [查看](./community/postgres-readonly-mcp/README.md) |
| `obsidian-vault-notes` | Obsidian 笔记库协同 | `grpc` | `ai.tools@v1`, `ui.right_side@v1`, `ui.sdui@v1`, `link.card@v1` | `productivity` | [查看](./community/obsidian-vault-notes/README.md) |

---

## 插件如何安装到 Verdor

幽篁采用**守护侧唯一落盘**原则（桌面端、终端 RustTUI 与移动端本机均不运行插件后端）：

- **用户全局安装**：将插件目录放置于 `~/.verdor/daemon/plugins/<plugin-id>/`；
- **工作区随仓安装**：将插件目录放置于 `<workspace>/.verdor/plugins/<plugin-id>/`（首次加载需在客户端完成基于 `manifest_hash` 的人工信任审批）。

以官方 WASM 沙箱模板为例：

```bash
make build-wasm
mkdir -p ~/.verdor/daemon/plugins/demo-wasm-plugin/wasm
cp official/demo-wasm-plugin/manifest.json ~/.verdor/daemon/plugins/demo-wasm-plugin/
cp dist/demo-wasm-plugin/plugin.wasm ~/.verdor/daemon/plugins/demo-wasm-plugin/wasm/plugin.wasm
```

---

## 仓库校验与索引构建

```bash
# 校验所有官方/社区插件的 listing.json、manifest.json 与安全约束
make validate

# 重新生成 registry/index.json 并检查索引一致性
make build-index

# 编译纯 Go WASM 沙箱插件示例（无需外部依赖）
make build-wasm
```

---

## 开源协议

- 仓库元数据、文档与官方参考插件源码采用 [MIT License](./LICENSE)；
- `community/` 下登记的第三方社区插件遵循各自 `listing.json` 与原仓库声明的开源协议。

## 发布官方市场

Infra 的 Cloudflare 根模块管理 `plugins.verdor.dev` 自定义域、Worker 骨架、D1、R2 和每 30 分钟的定时触发器。首次应用基础设施后，骨架在应用发布前返回 HTTP 503。请勿额外创建同名 DNS 记录。

在本仓库 GitHub Actions 中配置以下值。

| 类型 | 名称 | 来源 |
| --- | --- | --- |
| Organization Secret | `CLOUDFLARE_ACCOUNT_ID` | Infra 使用的 Cloudflare 账号 |
| Variable | `MARKET_D1_DATABASE_ID` | Infra 输出 `verdor_plugins_d1_database_id` |
| Organization Secret | `CLOUDFLARE_API_TOKEN` | 该账号的 Worker 发布和 D1 迁移凭据 |
| Secret | `VERDOR_MARKET_SYNC_SECRET` | 独立生成的高强度随机密钥，发布时写入 Worker 的 `SYNC_HMAC_SECRET` |

最后设置 `MARKET_D1_DATABASE_ID` 以启用完整发布。首次从 `master` 手动运行 `sync-publish.yml`，后续匹配路径的推送会自动发布。流程在临时配置中替换 D1 占位 ID，试打包、执行迁移、部署 Worker 与门户、签名同步目录，再核对公开快照中的条目与版本。首次发布前应确认自定义域证书已生效。

未设置 D1 变量时沿用仅同步模式，需要同时提供 `VERDOR_MARKET_SYNC_URL` 和 `VERDOR_MARKET_SYNC_SECRET`。未配置上游地址时定时任务跳过外部目录拉取。
