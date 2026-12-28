# 贡献与插件上架指南（Contributing to VerdorPlugins）

**简体中文** · [English](./CONTRIBUTING.en.md)

欢迎关注 **幽篁（Verdor，`verdor.dev`）插件市场**！

> **当前阶段协作说明**：Verdor 主体软件尚处于完善期，**当前阶段暂缓接收外部 Pull Request**；如对插件能力、市场索引或官方参考插件有新功能设想或问题反馈，请先提交 **Issue** 审定。待主体完善后，本仓库将按下方规范正式开放 **社区插件上架（`community/`）** 与 **`Fix` 类型快速补丁 PR**（官方插件与市场基础设施的新特性仍遵循先提 Issue 审定再开发原则，避免多方不同想法导致软件臃肿与不可维护）。

本仓库采用 **「官方源码与模板（`official/`） + 社区插件登记清单（`community/`） + 双区精选目录（`registry/{mcps,skills}/`） + 自动生成双总索引（`registry/index.json` 与 `registry/verdor-market.index.json`）」** 的混合组织模式。

---

## 目录规范

```text
community/<plugin-id>/
├── listing.json      # 必选：市场登记元数据（作者、仓库、分类、校验和、版本）
├── manifest.json     # 必选：与插件产物一致的 Verdor manifest.json（schemaVersion: 1）
└── README.md         # 必选：功能说明、权限用途、配置项与安装指引
```

> 官方插件位于 `official/<plugin-id>/`，官方保留内置能力说明位于 `official/builtin-catalog/<plugin-id>/`。

---

## 插件合规硬性要求

所有提交至 `community/` 的插件必须满足以下要求（可通过 `make validate` 一键本地校验）：

1. **插件 ID 合法且不占用保留前缀**：
   - 必须匹配正则 `^[a-z][a-z0-9-]{1,47}$`（纯小写 `kebab-case`）；
   - **严禁**使用官方保留前缀：`verdor-*`、`core-*`、`builtin-*`、`system-*`；
   - 目录名 `<plugin-id>` 必须与 `listing.json` 和 `manifest.json` 中的 `id` 完全一致。
2. **运行时与入口边界**：
   - 社区与外部插件 `runtime.kind` 允许 `"grpc"`、`"wasm"`、`"mcp"` 或 `"assets"`（`"builtin"` 仅限官方保留通道）；
   - `grpc` / `wasm` 必须提供安全的相对路径 `runtime.entrypoint`（禁止绝对路径或 `..` 目录穿越）；
   - `mcp` 必须声明 `runtime.mcpServer`，且禁止声明 `artifact.type@v1`、`host.artifact@v1`、`ui.window@v1`、`host.window@v1`；
   - `assets`（纯静态 Skill / 静态 `ui/` 视图 / 内联托管 `mcpServers`）禁止声明 `artifact.type@v1`、`host.artifact@v1`、`host.window@v1`；
   - `runtime.minHostProtocol` 不得高于当前协议版本 `1`。
3. **开放 `Ability` 能力声明方向严格校验（全部 28 项 = 12 `provides` + 16 `uses`）**：
   - `abilities.provides` 白名单（12 项）：`ai.tools@v1`、`ui.right_side@v1`、`ui.sdui@v1`、`ui.iframe@v1`、`ui.tui_canvas@v1`、`link.card@v1`、`board.status@v1`、`command.slash@v1`、`context.mention@v1`、`git.commit_message@v1`、`artifact.type@v1`、`ui.window@v1`；
   - `abilities.uses` 白名单（16 项）：`host.http@v1`、`host.secret@v1`、`host.session@v1`、`host.ui_effect@v1`、`host.storage@v1`、`host.session_read@v1`、`host.session_delivery@v1`、`host.workspace@v1`、`host.git@v1`、`host.project@v1`、`host.usage@v1`、`host.catalog@v1`、`host.events@v1`、`host.artifact@v1`、`host.auth@v1`、`host.window@v1`；
   - 严禁声明任何私有或宿主机浏览器控制（CDP/Playwright）能力，严禁声明 `events:*` 通配符或 `artifact:erase`。
4. **权限最小化与透明度**：
   - 所有申请权限须落在 `schemas/manifest.schema.json` 登记的 58 项固定权限与 3 类参数化权限（`network:<host>[:port]`、`secret:<key>`、`mcp:(stdio|remote):<id>`）范围内；
   - 声明 `host.http@v1` 时须列出 `network:<hostname>` 白名单；声明 `host.secret@v1` / `host.auth@v1` 时须列出 `secret:<key>` 与 `auth:account`；
   - 第三方市场插件的写操作 AI Tool 必须静态设置 `"requiresApproval": true`。
5. **`Right Side`、独立窗口与主题规范**：
   - 若配置 `rightSide.sheet.defaultWidthRatio`，须处于 `[0.45, 0.80]` 区间（默认 `0.75`）；`rightSide.views` 上限 `16` 项；`windows` 蓝图上限 `8` 项（至多 `1` 个 `autoOpenOnEnable: true`）；
   - `ui.sdui@v1` 与 `ui.iframe@v1` 必须使用宿主注入的语义化 Token（如 `--background`、`--primary`、`--emphasis`、`--verdor-radius-md`、`--verdor-ease` 等 35 项，无裸 `--radius`），禁止写死固定明暗色值割裂琴漆朱批 / 月下竹影双配色四态主题。
6. **禁止符号链接与敏感信息**：
   - 仓库内所有插件文件必须为常规文件，禁止提交符号链接；
   - 禁止包含任何真实 API Key、Token、`vhub_` 凭据或内网域名。

---

## 提交流程

1. Fork 本仓库并从 `master` 切出分支（如 `feat/community-my-plugin`）；
2. 在 `community/<plugin-id>/` 下创建 `listing.json`、`manifest.json` 与 `README.md`；
3. 运行本地校验并重建索引：

```bash
make validate
make build-index
```

4. 运行 `make check-index` 并确认 `git status` 中 `registry/index.json` 与 `registry/verdor-market.index.json` 均已同步更新，提交 Pull Request 并填写 PR 模板中的自查项。

---

## 行为准则

所有参与协作的开发者须遵守 [CODE_OF_CONDUCT.md](./CODE_OF_CONDUCT.md)。
