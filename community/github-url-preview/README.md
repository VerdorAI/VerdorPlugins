# `github-url-preview` · 开源仓库链接卡片增强（社区示例）

> 类型：社区 WASM 沙箱登记示例（不占用 `Right Side` 面板，仅提供 `link.card@v1`）

## 能力与权限说明

- **运行时**：`wasm`（单文件 `wasm/plugin.wasm`，全平台通用）；
- **提供能力**：`link.card@v1`；
- **申请权限**：`network:api.github.com`、`network:crates.io`（全部通过宿主 `host.http@v1` 白名单与 SSRF 拦截代理出网）。
