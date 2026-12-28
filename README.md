<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/VerdorAI/.github/main/profile/assets/verdor-banner-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/VerdorAI/.github/main/profile/assets/verdor-banner-light.png" />
  <img alt="VerdorPlugins · 幽篁插件市场与注册表" src="https://raw.githubusercontent.com/VerdorAI/.github/main/profile/assets/verdor-banner-light.png" width="100%" />
</picture>

<h1>VerdorPlugins</h1>

<p>
  <strong>幽篁（Verdor）官方插件市场、内置能力目录、参考插件源码与社区注册表</strong><br />
  gRPC / WASM / MCP / Assets 多运行时 · 双区精选市场（<code>plugins.verdor.dev</code>）· 零依赖自动化安全校验
</p>

<p>
  <strong>简体中文</strong> · <a href="./README.en.md">English</a>
</p>

<p>
  <a href="https://github.com/VerdorAI/VerdorPlugins/actions/workflows/validate-registry.yml"><img src="https://img.shields.io/github/actions/workflow/status/VerdorAI/VerdorPlugins/validate-registry.yml?branch=master&style=flat-square&label=Registry%20Check" alt="Registry Check" /></a>
  <a href="https://plugins.verdor.dev"><img src="https://img.shields.io/badge/Market-plugins.verdor.dev-6B5B95?style=flat-square" alt="plugins.verdor.dev" /></a>
  <img src="https://img.shields.io/badge/Runtimes-gRPC%20%7C%20WASM%20%7C%20MCP%20%7C%20Assets-2B5B84?style=flat-square" alt="Runtimes" />
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-4A6B5D?style=flat-square" alt="MIT License" /></a>
</p>

<p>
  <a href="#关于本仓库">关于本仓库</a> ·
  <a href="#插件目录总览">插件目录</a> ·
  <a href="#安装到-verdor">安装方式</a> ·
  <a href="#仓库校验与本地构建">校验与构建</a> ·
  <a href="#发布官方市场">发布市场</a> ·
  <a href="#幽篁生态">幽篁生态</a>
</p>

</div>

---

## 关于本仓库

**`VerdorAI/VerdorPlugins`** 是 **幽篁（Verdor，`verdor.dev`）** 的官方插件市场、参考实现与社区注册表仓库，同时承载 **`plugins.verdor.dev`** 边缘市场服务与静态门户：

1. **官方自有插件与参考开发模板（[`official/`](./official/)）**：
   - **开发模板**：与 `VerdorDaemon` 开放插件契约同步维护的 `go-grpc-plugins`（独立子进程）与 `wazero`（零外部依赖纯 Go WASM 沙箱）端到端参考实现；
   - **官方实用扩展**：覆盖 GitHub 协同、Linear 工作台、本地 Docker 巡检、Mermaid 流程图产物与受控 MCP 桥接的完整源码与清单；
   - **内置能力目录（[`official/builtin-catalog/`](./official/builtin-catalog/)）**：登记使用官方保留前缀（`verdor-*`）的系统级内置能力（如宿主机共享浏览器 `verdor-browser`），仅供检索与能力说明，不可被第三方覆盖安装。
2. **社区插件注册表与双区市场索引（[`community/`](./community/) · [`registry/`](./registry/)）**：
   - 登记经 JSON Schema 与安全边界核验的社区第三方插件（支持 `grpc`、`wasm`、`mcp`、`assets` 四类对外运行时，覆盖全部 28 项开放 Ability）；
   - 通过零依赖 Python 校验器（[`scripts/registry.py`](./scripts/registry.py)）自动生成兼容插件总索引 [`registry/index.json`](./registry/index.json) 与双区市场快照索引 [`registry/verdor-market.index.json`](./registry/verdor-market.index.json)（覆盖插件、精选 MCP Server 与 Skill 条目）。
3. **边缘市场 API 与零 CDN 门户（[`worker/`](./worker/) · [`web/`](./web/)）**：
   - 基于 Cloudflare Workers + D1 + R2 运行只读市场快照 API，并附带离线可用双主题静态浏览门户。

```mermaid
flowchart LR
  Official["official/<br/>官方源码 · 模板 · 内置目录"] --> Validator
  Community["community/<br/>社区插件清单"] --> Validator
  Curated["registry/mcps & skills<br/>精选 MCP / Skill"] --> Validator

  Validator["scripts/registry.py<br/>Schema 校验 · 安全门禁 · 索引生成"] --> Indexes["registry/index.json<br/>verdor-market.index.json"]
  Indexes --> Market["Cloudflare Worker + D1<br/>plugins.verdor.dev"]
  Market --> Clients["VerdorDesktop / VerdorCLI<br/>市场发现与受控安装"]
  Clients --> Daemon["VerdorDaemon 唯一落盘执行<br/>gRPC / wazero WASM / MCP / Assets"]
```

---

## 插件目录总览

> 完整结构化元数据与 `manifestSha256` 由 [`scripts/registry.py`](./scripts/registry.py) 自动校验并汇总至 [`registry/index.json`](./registry/index.json) 与 [`registry/verdor-market.index.json`](./registry/verdor-market.index.json)。

### 官方内置能力目录（Builtin）

> 注：本目录登记保留前缀的平台系统级说明条目（`channel: "builtin"`, `installable: false`）；随 `VerdorDaemon` 单二进制内置交付的常规开放插件（如 `verdor-github`、`verdor-pet`）位于 `VerdorDaemon/plugins/` 注册表中，独立于本市场目录计数。

| 插件 ID | 名称 | 说明 | 通道 | 文档 |
| --- | --- | --- | --- | --- |
| `verdor-browser` | 宿主机共享浏览器 | 基于 CDP/Playwright 的零穿透同屏协同浏览器（支持四档持久化隔离，内置于守护进程） | `builtin`（保留） | [查看](./official/builtin-catalog/verdor-browser/README.md) |

### 官方自有与参考插件（Official）

| 插件 ID | 名称 | 运行时 | 开放能力（Provides） | 分类 | 文档 |
| --- | --- | --- | --- | --- | --- |
| `demo-diagram` | 流程图产物（Mermaid 示例） | `grpc` | `artifact.type@v1`, `ui.sdui@v1` | `template`, `productivity` | [查看](./official/demo-diagram/README.md) |
| `demo-grpc-plugin` | Verdor Demo Workbench (gRPC) | `grpc` | `ai.tools@v1`, `ui.right_side@v1`, `ui.sdui@v1`, `ui.iframe@v1`, `ui.tui_canvas@v1`, `link.card@v1`, `board.status@v1`, `command.slash@v1` | `template` | [查看](./official/demo-grpc-plugin/README.md) |
| `demo-wasm-plugin` | Verdor Demo Sandbox (WASM) | `wasm` | `ai.tools@v1`, `ui.right_side@v1`, `ui.sdui@v1`, `link.card@v1`, `command.slash@v1` | `template`, `sandbox` | [查看](./official/demo-wasm-plugin/README.md) |
| `github-bridge` | GitHub 协同桥 | `grpc` | `ai.tools@v1`, `ui.right_side@v1`, `ui.sdui@v1`, `link.card@v1`, `board.status@v1`, `git.commit_message@v1` | `developer-tools` | [查看](./official/github-bridge/README.md) |
| `linear-workbench` | Linear 工作台 | `grpc` | `ai.tools@v1`, `ui.right_side@v1`, `ui.sdui@v1`, `ui.iframe@v1`, `link.card@v1`, `command.slash@v1`, `context.mention@v1` | `productivity` | [查看](./official/linear-workbench/README.md) |
| `docker-inspector` | Docker 容器巡检 | `grpc` | `ai.tools@v1`, `ui.right_side@v1`, `ui.sdui@v1`, `ui.tui_canvas@v1`, `board.status@v1` | `devops` | [查看](./official/docker-inspector/README.md) |
| `mcp-filesystem` | 受控工作区 MCP 桥接 | `mcp` | `ai.tools@v1` | `mcp` | [查看](./official/mcp-filesystem/README.md) |

### 社区插件登记（Community）

| 插件 ID | 名称 | 运行时 | 开放能力（Provides） | 分类 | 文档 |
| --- | --- | --- | --- | --- | --- |
| `github-url-preview` | 开源仓库链接卡片增强 | `wasm` | `link.card@v1` | `sandbox`, `developer-tools` | [查看](./community/github-url-preview/README.md) |
| `postgres-readonly-mcp` | PostgreSQL 只读查询助手 | `mcp` | `ai.tools@v1`, `ui.right_side@v1`, `ui.sdui@v1` | `mcp`, `database` | [查看](./community/postgres-readonly-mcp/README.md) |
| `obsidian-vault-notes` | Obsidian 笔记库协同 | `grpc` | `ai.tools@v1`, `ui.right_side@v1`, `ui.sdui@v1`, `link.card@v1` | `productivity` | [查看](./community/obsidian-vault-notes/README.md) |

---

## 安装到 Verdor

幽篁坚持 **守护侧唯一落盘执行** 原则（桌面端、终端 TUI 与移动端本机均不直接运行插件后端，全部由 `VerdorDaemon` 按独立进程 `grpc` / 同进程 `wazero` 线性内存沙箱 `wasm` / 托管 `mcp` / 免代码 `assets` 统一权限管控托管）：

- **用户全局安装**：将插件目录放置于 `~/.verdor/daemon/plugins/<plugin-id>/`（无显式记录时仅自动授予非敏感基础权限，敏感业务权限仍须在客户端显式批准）；
- **工作区随仓安装**：将插件目录放置于 `<workspace>/.verdor/plugins/<plugin-id>/`（默认拒绝，首次加载需在客户端完成绑定 `manifest_hash` 的人工信任审批）。

以官方零依赖 WASM 沙箱参考模板为例：

```bash
make build-wasm
mkdir -p ~/.verdor/daemon/plugins/demo-wasm-plugin/wasm
cp official/demo-wasm-plugin/manifest.json ~/.verdor/daemon/plugins/demo-wasm-plugin/
cp dist/demo-wasm-plugin/wasm/plugin.wasm ~/.verdor/daemon/plugins/demo-wasm-plugin/wasm/plugin.wasm
```

---

## 仓库校验与本地构建

```bash
# 校验全部 builtin / official / community 插件清单、Schema 与安全红线
make validate

# 同步重新生成 registry/index.json 与 registry/verdor-market.index.json（改动清单或精选条目后必跑）
make build-index

# 检查双索引是否与源文件完全一致（CI 同款门禁）
make check-index

# 运行注册表校验器、Cloudflare Worker 与 Go 参考插件单测
make test

# 零外部依赖编译官方 WASM 沙箱参考插件（产物写入 dist/demo-wasm-plugin/wasm/plugin.wasm）
make build-wasm

# 清理 dist/ 构建产物
make clean
```

**核心治理约束**：
- 插件 ID 须匹配 `^[a-z][a-z0-9-]{1,47}$`，保留前缀（`verdor-*` / `core-*` / `builtin-*` / `system-*`）仅限 `builtin` 目录；
- 第三方市场插件的写操作 AI Tool 必须静态声明 `"requiresApproval": true`（Daemon 进程内 `builtin` 通道的动态审批接口不向外部插件开放），禁止提交符号链接、闭源二进制或硬编码凭据；
- `official/demo-wasm-plugin` 维护独立零依赖 `go.mod`，禁止引入反射 Protobuf 运行时；根目录 `go.mod` 通过 `replace` 指向同级 `../VerdorDaemon`。

---

## 目录结构

```text
VerdorPlugins/
├── official/               # 官方参考模板、实用 gRPC/WASM/MCP 插件与 builtin-catalog/
├── community/              # 社区第三方插件登记清单与说明文档
├── registry/               # 分类定义、精选 mcps/ 与 skills/、安全通告与自动生成的总索引
├── schemas/                # manifest / marketplace-entry / market-listing JSON Schema
├── scripts/                # 零依赖 Python 校验器、安全门禁与索引生成器
├── worker/                 # Cloudflare Workers 只读市场 API、D1 迁移与测试
├── web/                    # 离线可用、零 CDN 双主题静态市场浏览门户
├── wrangler.toml           # Cloudflare Workers / D1 / R2 / Cron 部署配置
└── Makefile                # validate / build-index / check-index / test / build-wasm 入口
```

---

## 发布官方市场

Infra 的 Cloudflare 根模块管理 `plugins.verdor.dev` 自定义域、Worker 骨架、D1、R2 和每 30 分钟的定时触发器。首次应用基础设施后，骨架在应用发布前返回 HTTP 503，请勿额外创建同名 DNS 记录。

在本仓库 GitHub Actions 中配置以下值：

| 类型 | 名称 | 来源 |
| --- | --- | --- |
| Organization Secret | `CLOUDFLARE_ACCOUNT_ID` | Infra 使用的 Cloudflare 账号 |
| Variable | `MARKET_D1_DATABASE_ID` | Infra 输出 `verdor_plugins_d1_database_id` |
| Organization Secret | `CLOUDFLARE_API_TOKEN` | 该账号的 Worker 发布和 D1 迁移凭据 |
| Secret | `VERDOR_MARKET_SYNC_SECRET` | 独立生成的高强度随机密钥，发布时写入 Worker 的 `SYNC_HMAC_SECRET` |

最后设置 `MARKET_D1_DATABASE_ID` 以启用完整发布。首次从 `master` 手动运行 `sync-publish.yml`，后续匹配路径的推送会自动发布：流程在临时配置中替换 D1 占位 ID、试打包、执行迁移、部署 Worker 与门户、签名同步目录，再核对公开快照中的条目与版本（首次发布前应确认自定义域证书已生效）。

未设置 D1 变量时沿用仅同步模式，需同时提供 `VERDOR_MARKET_SYNC_URL` 和 `VERDOR_MARKET_SYNC_SECRET`；未配置上游地址时定时任务跳过外部目录拉取。

---

## 幽篁生态

| 项目 | 说明 |
| --- | --- |
| **[VerdorDaemon](https://github.com/VerdorAI/VerdorDaemon)** | Go 1.26 本地守护进程与多运行时插件宿主 |
| **[VerdorDesktop](https://github.com/VerdorAI/VerdorDesktop)** | Electron 45 + React 19 桌面端与纯 Web 工作台（集成双区市场画布） |
| **[VerdorCLI](https://github.com/VerdorAI/VerdorCLI)** | Rust 命令行、REPL 与全屏 TUI 客户端（支持插件 SDUI 与画布渲染） |
| **[VerdorMobile](https://github.com/VerdorAI/VerdorMobile)** | 面向 iOS / Android / HarmonyOS NEXT 的移动三端远控客户端（纯 `widgets.dart` SDUI 与独立窗降级） |
| **[VerdorHub](https://github.com/VerdorAI/VerdorHub)** | 可选自托管的零知识加密中继与账号节点中心 |
| **[VerdorIndex](https://github.com/VerdorAI/VerdorIndex)** | `verdor.dev` 官方门户、安装脚本与五端更新中心 |
| **[VerdorDocument](https://github.com/VerdorAI/VerdorDocument)** | 中央工程文档与 [开放插件 API 规范](https://github.com/VerdorAI/VerdorDocument/blob/master/engineering/spec/0005-product-open-plugin-api.md) |

---

## 参与贡献、安全与开源协议

- **上架投稿指南**：欢迎阅读 [CONTRIBUTING.md](./CONTRIBUTING.md)、[official/README.md](./official/README.md) 与 [community/README.md](./community/README.md)。
- **安全策略与行为准则**：详见 [SECURITY.md](./SECURITY.md) 与 [CODE_OF_CONDUCT.md](./CODE_OF_CONDUCT.md)。
- **开源协议**：
  - 本仓库元数据、文档与官方参考插件源码采用 [MIT License](./LICENSE)；
  - `community/` 下登记的第三方社区插件遵循各自 `listing.json` 与原仓库声明的开源协议。
