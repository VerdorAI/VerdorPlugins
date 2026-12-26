[简体中文](./bugfix.md) · **English**

> **PR Collaboration Policy**: External PRs are paused while the Verdor core matures; once open, focused `Fix` rapid-patch PRs are welcome via this template (see [CONTRIBUTING.en.md](../../CONTRIBUTING.en.md)).

<!-- PR title format: fix(<module>): <concise bugfix summary>; never include emojis in title or body -->

| Field | Details |
| ---- | ---- |
| Release Type | Bugfix (fixbug) |
| Scope | <!-- Modules, interfaces, or workflows affected by the bug --> |
| Compatibility | Backward-compatible |
| Rollout Impact | <!-- Hotfix / Regular merge for next release --> |
| Summary | <!-- 1-2 sentences summarizing the fixed bug and root cause --> |

## Bug & Root Cause (Why This Change)

- Symptom: <!-- Observed failure, error logs, or trigger conditions -->
- Root cause: <!-- Trace the actual root cause in code rather than applying a surface workaround -->

## Fix Implementation

- <!-- Describe the minimal fix, why it safely restores invariants, and why no unintended side effects are introduced -->

## Verification & Boundaries

- Reproduction & regression tests: `make validate && make build-index && make check-index && make test` (<!-- include reproduction steps, new regression tests, and pass evidence -->)
- Impact & rollout boundary: <!-- Blast-radius assessment on neighboring modules; merging to main does not equal deployed in production -->

## References

- Related plan: part of #<!-- Plan Issue number; use VerdorAI/<repo>#number for cross-repo links, or remove if N/A -->
- Related issue: Closes #<!-- Bug Issue number; use VerdorAI/<repo>#number for cross-repo links -->
- Source reference: <!-- Related investigation notes, error source, or commit permalink -->

## Pre-Submission Checklist

- [ ] Minimal-fix discipline followed: no unrelated refactors, formatting noise, or unapproved features bundled
- [ ] Root cause fixed at the source (no symptom-level workaround) with reliable automated regression verification
- [ ] Plugin IDs, reserved prefix isolation (`verdor-*`/`core-*`/`builtin-*`/`system-*` builtin-only), Ability directions, and `requiresApproval: true` on write tools validated
- [ ] Both `registry/index.json` and `registry/verdor-market.index.json` rebuilt via `make build-index` (never hand-edited)
- [ ] Zero symlinks, zero hardcoded secrets, zero spoofed archive `sha256`; `worker/` stays zero-dependency ESM and `wrangler.toml` keeps all-zero D1 placeholder ID
- [ ] Zero emojis, secrets, or local absolute paths in PR text or commits
