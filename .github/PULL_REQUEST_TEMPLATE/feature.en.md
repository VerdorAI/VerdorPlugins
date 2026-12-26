[简体中文](./feature.md) · **English**

> **PR Collaboration Policy**: External PRs are paused while the Verdor core matures; new features for official plugins or marketplace infrastructure require an approved Feature Issue before development (see [CONTRIBUTING.en.md](../../CONTRIBUTING.en.md)).

<!-- PR title format: feat(<module>): <concise summary>; never include emojis in title or body -->

| Field | Details |
| ---- | ---- |
| Release Type | Feature (feature) |
| Scope | <!-- Affected core modules, components, or interfaces --> |
| Compatibility | <!-- Backward-compatible / Breaking change (BREAKING CHANGE details) --> |
| Rollout Impact | <!-- Code merge only / Smooth rollout / Requires downtime or migration --> |
| Summary | <!-- 1-2 sentences summarizing the delivered capability and value --> |

## Why This Change

<!-- Explain the current gap, approved Issue decision context, core benefits, and explicit trade-offs (e.g. transitional paths or new prerequisites) -->

## What Changed

- <!-- Group delivered capabilities, contract changes, and key boundaries by module/responsibility rather than a raw file list -->

## Verification & Boundaries

- Automated & local checks: `make validate && make build-index && make check-index && make test` (<!-- add actual pass evidence or integration assertions -->)
- Deployment & dependencies: <!-- New env vars, lockfile/dependency updates, or migration prerequisites; do not conflate merged code with deployed environments -->
- Focus areas for reviewers (optional): <!-- 1-2 key contract boundaries, state transitions, or merge-order checks -->

## References

- Related plan: part of #<!-- Plan Issue number; use VerdorAI/<repo>#number for cross-repo links, or remove if N/A -->
- Related issue: Closes #<!-- Approved Feature Issue number; use VerdorAI/<repo>#number for cross-repo links -->
- Review & decision context: <!-- Link to the approved public Issue or discussion; changes affecting architecture boundaries, protocol contracts, new dependencies, or UX conventions involve team decisions and require core-maintainer review -->

## Pre-Submission Checklist

- [ ] Implementation, automated tests, and corresponding docs/indexes are complete (no disabled/over-mocked tests masquerading as real verification)
- [ ] Any breaking contract changes are explicitly marked `BREAKING CHANGE` with a migration path
- [ ] Plugin IDs, reserved prefix isolation (`verdor-*`/`core-*`/`builtin-*`/`system-*` builtin-only), Ability directions, and `requiresApproval: true` on write tools validated
- [ ] Both `registry/index.json` and `registry/verdor-market.index.json` rebuilt via `make build-index` (never hand-edited)
- [ ] Zero symlinks, zero hardcoded secrets, zero spoofed archive `sha256`; `worker/` stays zero-dependency ESM and `wrangler.toml` keeps all-zero D1 placeholder ID
- [ ] Zero emojis, secrets, or local absolute paths in PR text or commits
