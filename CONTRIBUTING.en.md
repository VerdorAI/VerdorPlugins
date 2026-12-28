# Contributing & Plugin Listing Guide (VerdorPlugins)

[简体中文](./CONTRIBUTING.md) · **English**

Thank you for your interest in the **Verdor (`verdor.dev`) Plugin Marketplace**!

> **Current Stage Collaboration Notice**: The Verdor core software is still under active refinement, so **external Pull Requests are paused at the current stage**. Please submit an **Issue** for plugin ideas, marketplace feedback, or bug reports so they can be reviewed first. Once the core software matures, this repository will officially open for **community plugin listings (`community/`)** and **`Fix` rapid-patch PRs** (new features for official plugins or marketplace infrastructure will continue to require Issue review and approval before development to prevent bloat and unmaintainable divergence).

This repository uses a hybrid structure of **Official Source & Templates (`official/`) + Community Plugin Listing Manifests (`community/`) + Dual-Zone Curated Entries (`registry/{mcps,skills}/`) + Auto-Generated Dual Indexes (`registry/index.json` and `registry/verdor-market.index.json`)**.

---

## Directory Specification

```text
community/<plugin-id>/
├── listing.json      # Required: marketplace metadata (author, repo, category, checksum, version)
├── manifest.json     # Required: Verdor manifest.json matching the plugin artifact (schemaVersion: 1)
└── README.md         # Required: feature overview, permission rationale, configuration & install guide
```

> Official plugins reside in `official/<plugin-id>/`; official reserved built-in catalog entries reside in `official/builtin-catalog/<plugin-id>/`.

---

## Plugin Compliance Hard Requirements

All plugins submitted to `community/` must satisfy the following rules (verified locally via `make validate`):

1. **Valid Plugin ID Without Reserved Prefixes**:
   - Must match `^[a-z][a-z0-9-]{1,47}$` (lowercase `kebab-case`);
   - **Strictly forbidden** from using reserved official prefixes: `verdor-*`, `core-*`, `builtin-*`, `system-*`;
   - Directory name `<plugin-id>` must match `id` in both `listing.json` and `manifest.json`.
2. **Runtime & Entrypoint Boundaries**:
   - Community and external plugins may use `"grpc"`, `"wasm"`, `"mcp"`, or `"assets"` for `runtime.kind` (`"builtin"` is reserved exclusively for official built-in channels);
   - `grpc` / `wasm` must specify a safe relative `runtime.entrypoint` (no absolute paths or `..` traversal);
   - `mcp` must declare `runtime.mcpServer` and cannot declare `artifact.type@v1`, `host.artifact@v1`, `ui.window@v1`, or `host.window@v1`;
   - `assets` (static Skills / static `ui/` views / inline managed `mcpServers`) cannot declare `artifact.type@v1`, `host.artifact@v1`, or `host.window@v1`;
   - `runtime.minHostProtocol` must not exceed current host protocol version `1`.
3. **Strict Open `Ability` Direction Validation (All 28 Abilities = 12 `provides` + 16 `uses`)**:
   - `abilities.provides` allowlist (12): `ai.tools@v1`, `ui.right_side@v1`, `ui.sdui@v1`, `ui.iframe@v1`, `ui.tui_canvas@v1`, `link.card@v1`, `board.status@v1`, `command.slash@v1`, `context.mention@v1`, `git.commit_message@v1`, `artifact.type@v1`, `ui.window@v1`;
   - `abilities.uses` allowlist (16): `host.http@v1`, `host.secret@v1`, `host.session@v1`, `host.ui_effect@v1`, `host.storage@v1`, `host.session_read@v1`, `host.session_delivery@v1`, `host.workspace@v1`, `host.git@v1`, `host.project@v1`, `host.usage@v1`, `host.catalog@v1`, `host.events@v1`, `host.artifact@v1`, `host.auth@v1`, `host.window@v1`;
   - Declaring private or host shared browser control (CDP/Playwright) abilities, wildcard `events:*`, or `artifact:erase` is strictly prohibited.
4. **Least-Privilege Permissions & Transparency**:
   - All requested permissions must belong to the 58 fixed permissions or 3 parameterized patterns (`network:<host>[:port]`, `secret:<key>`, `mcp:(stdio|remote):<id>`) defined in `schemas/manifest.schema.json`;
   - When declaring `host.http@v1`, explicitly list `network:<hostname>` allowlist entries; when declaring `host.secret@v1` / `host.auth@v1`, list `secret:<key>` and `auth:account`;
   - Write-type AI Tools in third-party marketplace plugins must statically set `"requiresApproval": true`.
5. **`Right Side`, Independent Window & Theme Compliance**:
   - If configured, `rightSide.sheet.defaultWidthRatio` must fall within `[0.45, 0.80]` (default `0.75`); `rightSide.views` max `16` items; `windows` blueprints max `8` items (at most `1` with `autoOpenOnEnable: true`);
   - `ui.sdui@v1` and `ui.iframe@v1` must consume host-injected semantic theme tokens (such as `--background`, `--primary`, `--emphasis`, `--verdor-radius-md`, `--verdor-ease`, etc. — 35 tokens in total, no bare `--radius`) rather than hardcoding fixed colors across the dual palettes (`qinqi` / `moon`).
6. **No Symlinks or Secrets**:
   - Every submitted file must be a regular file — symlinks are forbidden;
   - Never commit real API keys, tokens, `vhub_` credentials, or internal hostnames.

---

## Submission Workflow

1. Fork this repository and branch from `master` (e.g. `feat/community-my-plugin`);
2. Create `listing.json`, `manifest.json`, and `README.md` under `community/<plugin-id>/`;
3. Run local validation and rebuild the index:

```bash
make validate
make build-index
```

4. Run `make check-index` and confirm both `registry/index.json` and `registry/verdor-market.index.json` are updated in `git status`, then submit a Pull Request with the PR checklist completed.

---

## Code of Conduct

All participating developers must abide by the [Code of Conduct](./CODE_OF_CONDUCT.en.md).
