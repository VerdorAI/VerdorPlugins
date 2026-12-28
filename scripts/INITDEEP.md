<!-- init-deep:synced@031fcfe -->

# scripts · 知识索引

## 概述

`scripts/` 是 `VerdorPlugins` 的零外部依赖治理工具链与发布脚本目录，由 Python 3 标准库校验/索引引擎（`registry.py`、`market_registry.py`）、`unittest` 安全门禁测试套件（`test_registry.py`、`test_open_rside_v2.py`、`test_window_api.py`）以及 Cloudflare Workers 自动化部署脚本（`deploy-market.sh`）组成，负责保障插件清单、双区精选条目与边缘市场发布的一致性与安全性。

## 目录结构

```text
scripts/
├── registry.py             # 统一 CLI 入口（validate / build / build --check）：manifest/listing 校验与双索引落盘
├── market_registry.py      # verdor-market.v1 双区精选校验、4 类安全 PR 门禁、风险分级推导与快照构建
├── deploy-market.sh        # Cloudflare Wrangler 部署脚本（D1 占位 ID 替换、试打包、迁移与密钥注入）
├── test_registry.py        # 4 类负向安全门禁、BUG 0183 回归、artifactTypes 与精选条目单元测试
├── test_open_rside_v2.py   # 开放 RSide v2 蓝图、host.auth@v1 与同级 VerdorDaemon 清单对齐测试
└── test_window_api.py      # ui.window@v1 / host.window@v1 蓝图、window:* 权限与风险分级单测
```

## 导航指南

| 任务 | 位置 | 说明 |
| --- | --- | --- |
| 修改 `manifest.json` / `listing.json` 校验规则或 CLI 行为 | [`registry.py`](./registry.py) | `discover_plugin_dirs()`、`validate_manifest()`、`validate_listing()`、`build_index_document()`、`main()` |
| 调整权限词典、Ability 白名单、安全门禁或风险分级推导 | [`market_registry.py`](./market_registry.py) | `PROVIDES_ABILITIES`、`USES_ABILITIES`、`FIXED_PERMISSIONS`、`derive_trust_tier()`、`build_market_snapshot()` |
| 核对精选条目校验与 legacy 投影规则 | [`market_registry.py`](./market_registry.py) | `validate_curated_entry()`、`convert_legacy_plugin_to_market_item()`、`collect_curated_market_entries()` |
| 补充安全门禁回归测试或 RSide v2 / 独立窗口契约用例 | [`test_registry.py`](./test_registry.py) · [`test_open_rside_v2.py`](./test_open_rside_v2.py) · [`test_window_api.py`](./test_window_api.py) | 零依赖 `unittest`，通过 `make test-registry` 执行 |
| 修改 Cloudflare Worker / D1 生产部署步骤 | [`deploy-market.sh`](./deploy-market.sh) | 锁定 `wrangler@4.171.0`，操作 [`wrangler.toml`](../wrangler.toml) 临时副本 |

## 约定

1. **零外部依赖原则**：`registry.py`、`market_registry.py` 与全部 `test_*.py` 仅使用 Python 3 标准库（CI 使用 Python 3.12），无需 `pip install` 或虚拟环境即可在任意环境运行。
2. **双索引单一事实来源**：执行 `python3 scripts/registry.py build`（即 `make build-index`）时同步生成 [`registry/index.json`](../registry/index.json)（兼容旧版，按 `builtin -> official -> community` 排序）与 [`registry/verdor-market.index.json`](../registry/verdor-market.index.json)（`verdor-market.v1` 双区快照，精选条目 `registry/{plugins,mcps,skills}/` 优先覆盖同 ID 投影条目）；`build --check` 同时核验两份文件。
3. **4 类强制安全 PR 门禁（`market_registry.py`）**：
   - **规则 1（`OVERVIEW.md` 反垃圾）**：体积上限 32 KiB，禁止外链徽章图（`shields.io` 等）、安装命令代码块及 `Changelog` / `Contributing` / `License` / `Installation` 冗余大段；
   - **规则 2（明文凭据扫描）**：`scan_secrets()` 拦截 GitHub Token、OpenAI/Anthropic/Google/AWS/Slack 密钥与私钥头；
   - **规则 3（哈希、SSRF 与符号链接拦截）**：要求 `sha256` 为 64 位小写 hex、远程 URL 为公网 HTTPS（`is_private_or_loopback_host`）、禁止 `/releases/releases/` 重复路径段、禁止符号链接与路径穿越；
   - **规则 4（`SKILL.md` 防提示词外泄与脚本提权）**：`validate_skill_markdown()` 拦截读取私密文件/管道远程执行/反弹 Shell/越狱指令；技能目录总大小上限 5 MiB；含 `scripts/` 子目录自动触发 `hasScripts=True` 并升格风险等级至 `T3`。
4. **不可伪造风险推导与死链拦截（BUG 0183 红线）**：
   - `derive_trust_tier()` 严格按单调高危顺序 `T3 > T2 > T1 > T0` 静态推导，杜绝远程 MCP 或复合权限被降级；
   - `convert_legacy_plugin_to_market_item()` 严禁拿 `manifestSha256` 冒充 `.zip` 安装包哈希，禁止跨原生平台复用同一压缩包哈希；尚未发布独立真实 `source.artifacts` 的 legacy 插件必须投影为 `status: "unlisted"` 且 `artifacts: []`，防止线上目录暴露 404 死链。
5. **与 `VerdorDaemon` 契约双向同步**：`PROVIDES_ABILITIES`（12 项）、`USES_ABILITIES`（16 项）、`FIXED_PERMISSIONS`（58 项 + 3 类参数化模式）、`rightSide` v2 蓝图（`chromeMode`/`keepAlive`/`views` 上限 16/模板上限 256 字节）、`windows` 蓝图（上限 8 项）与 `artifactTypes` 校验须与 [`schemas/manifest.schema.json`](../schemas/manifest.schema.json)、[`schemas/market-listing.schema.json`](../schemas/market-listing.schema.json) 及 `VerdorDaemon` 同步演进。
6. **生产部署脚本安全隔离（`deploy-market.sh`）**：必须使用 `umask 077` 在临时目录写入 `bindings.json` 并通过 `trap` 清理临时 `.wrangler-deploy-$$.toml` 与密钥目录，避免凭据被静态资产目录 [`web/`](../web/index.html) 打包泄露；校验 `MARKET_D1_DATABASE_ID` 为合法 UUID 且非全零占位符。

## 反模式

- **只改 Python 校验逻辑不改 JSON Schema（或反向只改 Schema）**：会导致本地校验、编辑器补全与 `test_open_rside_v2.py` 断言失配，必须同步更新 [`schemas/`](../schemas/manifest.schema.json)。
- **在 `convert_legacy_plugin_to_market_item()` 中回退使用 `manifestSha256` 或拼接裸 `/releases`**：会重新触发 BUG 0183，向线上暴露校验和造假或 `/releases/releases/download/` 404 死链。
- **把 `wrangler.toml` 中的占位 `database_id` 直接改成生产 ID 提交入库**：`deploy-market.sh` 依赖 `grep -qx "database_id = \"$placeholder\"" wrangler.toml` 精确匹配占位符，硬编码生产 ID 会破坏自动化部署并泄漏基础设施标识。
- **绕过 `test_registry.py` 新增宽松放行条件**：例如放开 `events:*` 通配符、`artifact:erase`、`mcp`/`assets` 声明 `artifact.type@v1` 或 `http://`/私网远程 MCP 地址，均违背默认拒绝基线。

## 调试路径

1. **复现清单或精选条目校验失败**：
   ```bash
   make validate
   make build-index && make check-index
   ```
   输出会逐条指明 `<rel>/manifest.json`、`<rel>/listing.json` 或 `OVERVIEW.md` / `SKILL.md` 的具体违规字段。
2. **运行全部 Python 校验器与安全门禁单测**：
   ```bash
   make test-registry
   # 或单独定位某个用例
   python3 -m unittest scripts/test_registry.py -v
   python3 -m unittest scripts/test_open_rside_v2.py -v
   ```
   注：`test_open_rside_v2.py` 中 `test_builtin_verdor_github_v2_manifest_passes_validator` 会在同级存在 `../VerdorDaemon/plugins/github/manifest.json` 时自动执行跨仓对账，缺失时安全跳过。
3. **排查 `deploy-market.sh` 发布故障**：先核查环境变量 `CLOUDFLARE_ACCOUNT_ID`、`CLOUDFLARE_API_TOKEN`、`SYNC_HMAC_SECRET`、`MARKET_D1_DATABASE_ID` 是否非空且非占位 UUID，再检查 [`wrangler.toml`](../wrangler.toml) 中占位行是否被修改；脚本会先执行 `wrangler deploy --dry-run` 再应用 D1 迁移，出错时 `trap` 会自动回收临时文件。
