# Contributing & Plugin Listing Guide (VerdorPlugins)

[简体中文](./CONTRIBUTING.md) · **English**

Thank you for your interest in the **Verdor (`verdor.dev`) Plugin Marketplace**!

> **Current Stage Collaboration Notice**: The Verdor core software is still under active refinement, so **external Pull Requests are paused at the current stage**. Please submit an **Issue** for plugin ideas, marketplace feedback, or bug reports so they can be reviewed first. Once the core software matures, this repository will officially open for **community plugin listings (`community/`)** and **`Fix` rapid-patch PRs** (new features for official plugins or marketplace infrastructure will continue to require Issue review and approval before development to prevent bloat and unmaintainable divergence).

This repository uses a hybrid structure of **Official Source & Templates (`official/`) + Community Plugin Listing Manifests (`community/`) + Auto-Generated Unified Indexes (`registry/index.json`)**.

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
   - `runtime.kind` permits only `"grpc"`, `"wasm"`, or `"mcp"`;
   - `grpc` / `wasm` must specify a safe relative `runtime.entrypoint` (no absolute paths or `..` traversal);
   - `mcp` must declare `runtime.mcpServer`;
   - `runtime.minHostProtocol` must not exceed current host protocol version `1`.
3. **Strict Open `Ability` Direction Validation**:
   - `abilities.provides` allowlist: `ai.tools@v1`, `ui.right_side@v1`, `ui.sdui@v1`, `ui.iframe@v1`, `ui.tui_canvas@v1`, `link.card@v1`, `board.status@v1`;
   - `abilities.uses` allowlist: `host.http@v1`, `host.secret@v1`, `host.session@v1`, `host.ui_effect@v1`;
   - Declaring private or host shared browser control (CDP/Playwright) abilities is strictly prohibited.
4. **Least-Privilege Permissions & Transparency**:
   - When declaring `host.http@v1`, explicitly list `network:<host>` allowlist entries in `permissions`;
   - When declaring `host.secret@v1`, explicitly list `secret:<key>` entries;
   - Write-type AI Tools must set `"requiresApproval": true`.
5. **`Right Side` Panel & Theme Compliance**:
   - If configured, `rightSide.sheet.defaultWidthRatio` must fall within `[0.45, 0.80]` (default `0.75`);
   - `ui.sdui@v1` and `ui.iframe@v1` must consume semantic theme tokens (e.g. `--background`, `--primary`, `--verdor-ease`) rather than hardcoding fixed light/dark colors.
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

4. Confirm `registry/index.json` is updated in `git status`, then submit a Pull Request with the PR checklist completed.

---

## Code of Conduct

All participating developers must abide by the [Code of Conduct](./CODE_OF_CONDUCT.en.md).
