#!/usr/bin/env python3
"""VerdorPlugins rightSide.activation 声明式规则与 i18n.rightSideInactiveHint 校验单测（design/0102）。"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import registry as reg


def _base_manifest(
    *,
    plugin_id: str = "demo-activation",
    runtime: dict[str, Any] | None = None,
    permissions: list[str] | None = None,
    activation: dict[str, Any] | None = None,
    i18n: dict[str, Any] | None = None,
) -> dict[str, Any]:
    manifest: dict[str, Any] = {
        "schemaVersion": 1,
        "id": plugin_id,
        "displayName": "Activation Demo",
        "version": "1.0.0",
        "runtime": runtime or {"kind": "grpc", "entrypoint": "./bin/plugin-server", "minHostProtocol": 1},
        "abilities": {
            "provides": ["ui.right_side@v1", "ui.sdui@v1"],
            "uses": ["host.storage@v1"],
        },
        "permissions": permissions if permissions is not None else ["storage:own"],
        "rightSide": {
            "register": True,
            "title": "Demo",
            "uiMode": "declarative",
        },
    }
    if activation is not None:
        manifest["rightSide"]["activation"] = activation
    if i18n is not None:
        manifest["i18n"] = i18n
    return manifest


def _validate(manifest: dict[str, Any], *, allow_reserved: bool = False) -> list[str]:
    with tempfile.TemporaryDirectory() as td:
        pdir = Path(td) / str(manifest["id"])
        pdir.mkdir()
        return reg.validate_manifest(pdir, manifest, allow_reserved=allow_reserved, check_local_ui=False)


class RightSideActivationManifestTest(unittest.TestCase):
    def test_schema_matches_activation_and_dual_i18n_contracts(self) -> None:
        schema = json.loads((reg.ROOT / "schemas" / "manifest.schema.json").read_text(encoding="utf-8"))
        act = schema["properties"]["rightSide"]["properties"]["activation"]
        self.assertFalse(act["additionalProperties"])
        self.assertEqual(set(act["properties"].keys()), reg.ACTIVATION_ALLOWED_KEYS)
        self.assertEqual(set(act["properties"]["contexts"]["items"]["enum"]), reg.ACTIVATION_CONTEXTS)
        self.assertTrue(act["properties"]["contexts"]["uniqueItems"])
        self.assertEqual(act["properties"]["contexts"]["maxItems"], 2)
        self.assertEqual(set(act["properties"]["gitHostKinds"]["items"]["enum"]), reg.ACTIVATION_GIT_HOST_KINDS)
        self.assertTrue(act["properties"]["gitHostKinds"]["uniqueItems"])
        self.assertEqual(act["properties"]["gitHostKinds"]["maxItems"], 8)
        self.assertEqual(act["properties"]["anyWorkspaceFiles"]["maxItems"], 16)
        self.assertEqual(act["properties"]["allWorkspaceFiles"]["maxItems"], 16)
        self.assertEqual(act["properties"]["requiredSettings"]["maxItems"], 8)
        self.assertEqual(act["properties"]["requiredSecrets"]["maxItems"], 8)
        self.assertEqual(act["properties"]["inactiveHint"]["maxLength"], 120)
        self.assertEqual(set(act["properties"]["inactiveAction"]["enum"]), reg.ACTIVATION_INACTIVE_ACTIONS)

        any_of = act["properties"]["anyOf"]
        self.assertEqual(any_of["maxItems"], 8)
        clause = any_of["items"]
        self.assertFalse(clause["additionalProperties"])
        self.assertNotIn("anyOf", clause["properties"])
        self.assertEqual(set(clause["properties"].keys()), reg.ACTIVATION_CLAUSE_ALLOWED_KEYS)

        i18n = schema["properties"]["i18n"]
        locales_hint = i18n["properties"]["locales"]["additionalProperties"]["properties"]["rightSideInactiveHint"]
        top_tag_props = next(iter(i18n["patternProperties"].values()))["properties"]
        top_hint = top_tag_props["rightSideInactiveHint"]
        for hint_schema in (locales_hint, top_hint):
            self.assertEqual(hint_schema["type"], "string")
            self.assertEqual(hint_schema["maxLength"], 120)

    def test_valid_three_branch_github_style_activation_passes(self) -> None:
        manifest = _base_manifest(
            plugin_id="verdor-github",
            runtime={"kind": "builtin", "minHostProtocol": 1},
            permissions=["storage:own", "secret:github_token"],
            activation={
                "contexts": ["session", "welcome"],
                "allowArchivedSession": True,
                "requiresWorkspace": True,
                "anyOf": [
                    {"requiresGitRepo": True, "gitHostKinds": ["github"]},
                    {"requiresGitRepo": True, "requiredSettings": ["github_host"]},
                    {"requiresWorkspace": True, "requiredSettings": ["default_repo:{project_id}"]},
                ],
                "dynamicCheck": False,
                "inactiveHint": "选择关联 GitHub 的项目后可用",
                "inactiveAction": "select_project",
            },
            i18n={
                "en-US": {"rightSideInactiveHint": "Select a GitHub repository project to enable"},
                "locales": {"zh-CN": {"rightSideInactiveHint": "选择关联 GitHub 的项目后可用"}},
            },
        )
        self.assertEqual(_validate(manifest, allow_reserved=True), [])

        full_clause = _base_manifest(
            permissions=["storage:own", "secret:api_token"],
            activation={
                "contexts": ["session"],
                "allowArchivedSession": False,
                "requiresWorkspace": True,
                "requiresGitRepo": True,
                "gitHostKinds": ["github", "gitlab", "gitea", "bitbucket", "local"],
                "anyWorkspaceFiles": [".github/workflows", "go.mod", "a" * 128],
                "allWorkspaceFiles": ["package.json", ".devcontainer/devcontainer.json"],
                "requiredSettings": ["endpoint.url_v2", "scope:{project_id}"],
                "requiredSecrets": ["api_token"],
                "dynamicCheck": True,
                "inactiveHint": "中" * 120,
                "inactiveAction": "open_settings",
            },
        )
        self.assertEqual(_validate(full_clause), [])

    def test_rejects_unknown_keys_and_nested_any_of(self) -> None:
        bad_top = _base_manifest(activation={"unknownFlag": True, "contexts": ["session"]})
        errs_top = _validate(bad_top)
        self.assertTrue(any("未允许字段" in e and "unknownFlag" in e for e in errs_top), errs_top)

        nested = _base_manifest(
            activation={
                "anyOf": [
                    {
                        "requiresWorkspace": True,
                        "anyOf": [{"requiresGitRepo": True}],
                    }
                ]
            }
        )
        errs_nested = _validate(nested)
        self.assertTrue(any("严禁嵌套 anyOf" in e for e in errs_nested), errs_nested)

        bad_clause_key = _base_manifest(
            activation={"anyOf": [{"contexts": ["welcome"], "extraClauseKey": 1}]}
        )
        errs_clause = _validate(bad_clause_key)
        self.assertTrue(any("contexts" in e and "extraClauseKey" in e for e in errs_clause), errs_clause)

        too_many_clauses = _base_manifest(
            activation={"anyOf": [{"requiresWorkspace": True} for _ in range(9)]}
        )
        errs_count = _validate(too_many_clauses)
        self.assertTrue(any("anyOf" in e and "超过上限 8" in e for e in errs_count), errs_count)

    def test_workspace_file_path_guards(self) -> None:
        for ok_path in ("go.mod", ".github/workflows", "src/main.rs", ".env.example", "a" * 128):
            self.assertIsNone(reg.validate_activation_workspace_file_path(ok_path), ok_path)

        bad_paths: list[Any] = [
            123,
            None,
            "",
            "   ",
            " go.mod",
            "go.mod ",
            "a" * 129,
            "中" * 43,
            "/etc/passwd",
            "C:/Windows/win.ini",
            "d:relative.txt",
            "dir\\file.txt",
            "../secret.env",
            "a/../b.json",
            "./go.mod",
            ".",
            "a/./b.json",
            "a//b.json",
            "dir/",
            "*.json",
            "file?.txt",
            "a[0].txt",
            "a].txt",
            "bad\x00name",
            "bad\nname",
            "bad\tname",
            "bad\x7fname",
        ]
        for bad_path in bad_paths:
            self.assertIsNotNone(reg.validate_activation_workspace_file_path(bad_path), repr(bad_path))

        bad_manifest = _base_manifest(
            activation={
                "anyWorkspaceFiles": ["../escape", "./dot.json", "*.yaml"],
                "allWorkspaceFiles": [f"file-{i}.txt" for i in range(17)],
            }
        )
        errs = _validate(bad_manifest)
        self.assertTrue(any("anyWorkspaceFiles[0]" in e and ".." in e for e in errs), errs)
        self.assertTrue(any("anyWorkspaceFiles[1]" in e and "./" in e for e in errs), errs)
        self.assertTrue(any("anyWorkspaceFiles[2]" in e and "通配符" in e for e in errs), errs)
        self.assertTrue(any("allWorkspaceFiles" in e and "超过上限 16" in e for e in errs), errs)

    def test_required_settings_placeholder_and_limits(self) -> None:
        ok = _base_manifest(
            activation={
                "requiredSettings": [
                    "github_host",
                    "default_repo:{project_id}",
                    "ns.key-1:{project_id}:v2",
                ]
            }
        )
        self.assertEqual(_validate(ok), [])

        bad = _base_manifest(
            activation={
                "requiredSettings": [
                    "",
                    "bad{other_id}",
                    "bad space",
                    "bad/slash",
                    "foo{pro{project_id}ject_id}bar",
                    "a" * 129,
                ]
            }
        )
        errs = _validate(bad)
        for idx in range(6):
            self.assertTrue(any(f"requiredSettings[{idx}]" in e for e in errs), (idx, errs))

        too_many = _base_manifest(activation={"requiredSettings": [f"k{i}" for i in range(9)]})
        errs_many = _validate(too_many)
        self.assertTrue(any("requiredSettings" in e and "超过上限 8" in e for e in errs_many), errs_many)

    def test_required_secrets_cross_checked_against_permissions(self) -> None:
        ok = _base_manifest(
            permissions=["storage:own", "secret:github_token", "secret:webhook_key"],
            activation={
                "requiredSecrets": ["github_token"],
                "anyOf": [{"requiredSecrets": ["webhook_key"]}],
            },
        )
        self.assertEqual(_validate(ok), [])

        undeclared = _base_manifest(
            permissions=["storage:own", "secret:github_token"],
            activation={
                "requiredSecrets": ["missing_token"],
                "anyOf": [{"requiredSecrets": ["secret:github_token", "other_missing"]}],
            },
        )
        errs = _validate(undeclared)
        self.assertTrue(any("missing_token" in e and "secret:missing_token" in e for e in errs), errs)
        self.assertTrue(any("secret:github_token" in e for e in errs), errs)
        self.assertTrue(any("other_missing" in e and "secret:other_missing" in e for e in errs), errs)

        perms = ["storage:own"] + [f"secret:k{i}" for i in range(9)]
        too_many = _base_manifest(permissions=perms, activation={"requiredSecrets": [f"k{i}" for i in range(9)]})
        errs_many = _validate(too_many)
        self.assertTrue(any("requiredSecrets" in e and "超过上限 8" in e for e in errs_many), errs_many)

    def test_dynamic_check_runtime_restrictions(self) -> None:
        for forbidden_kind, rt in (
            ("assets", {"kind": "assets", "minHostProtocol": 1}),
            ("mcp", {"kind": "mcp", "mcpServer": "demo", "minHostProtocol": 1}),
        ):
            bad = _base_manifest(runtime=rt, activation={"dynamicCheck": True})
            errs = _validate(bad)
            self.assertTrue(any("dynamicCheck=true" in e and forbidden_kind in e for e in errs), errs)

            ok_false = _base_manifest(runtime=rt, activation={"dynamicCheck": False})
            self.assertEqual(_validate(ok_false), [])

        for allowed_rt, pid, allow_res in (
            ({"kind": "grpc", "entrypoint": "./bin/p", "minHostProtocol": 1}, "demo-grpc", False),
            ({"kind": "wasm", "entrypoint": "./p.wasm", "minHostProtocol": 1}, "demo-wasm", False),
            ({"kind": "builtin", "minHostProtocol": 1}, "verdor-dyn", True),
        ):
            ok = _base_manifest(plugin_id=pid, runtime=allowed_rt, activation={"dynamicCheck": True})
            self.assertEqual(_validate(ok, allow_reserved=allow_res), [])

    def test_inactive_hint_and_whitelists_validation(self) -> None:
        for action in ("", "select_project", "start_session", "open_settings"):
            ok = _base_manifest(activation={"inactiveAction": action, "inactiveHint": "字" * 120})
            self.assertEqual(_validate(ok), [])

        bad_hints = [
            ("length", "字" * 121, "120"),
            ("html_open", "请点击 <settings>", "HTML"),
            ("html_close", "配置 > 继续", "HTML"),
            ("ctrl_nl", "第一行\n第二行", "控制字符"),
            ("ctrl_tab", "含\t制表符", "控制字符"),
            ("ctrl_nul", "含\x00空字节", "控制字符"),
        ]
        for label, hint, expected in bad_hints:
            errs = _validate(_base_manifest(activation={"inactiveHint": hint}))
            self.assertTrue(any("inactiveHint" in e and expected in e for e in errs), (label, errs))

        bad_enums = _base_manifest(
            activation={
                "contexts": ["session", "session", "invalid_ctx"],
                "inactiveAction": "open_browser",
                "gitHostKinds": ["github", "github", "svn", "GitHub"],
            }
        )
        errs = _validate(bad_enums)
        self.assertTrue(any("contexts" in e and "超过上限 2" in e for e in errs), errs)
        self.assertTrue(any("contexts" in e and "重复项" in e for e in errs), errs)
        self.assertTrue(any("invalid_ctx" in e for e in errs), errs)
        self.assertTrue(any("inactiveAction" in e and "open_browser" in e for e in errs), errs)
        self.assertTrue(any("gitHostKinds" in e and "重复项" in e for e in errs), errs)
        self.assertTrue(any("svn" in e for e in errs), errs)
        self.assertTrue(any("GitHub" in e for e in errs), errs)

    def test_i18n_right_side_inactive_hint_both_forms(self) -> None:
        valid = _base_manifest(
            i18n={
                "en-US": {"rightSideInactiveHint": "A" * 120},
                "locales": {"zh-CN": {"rightSideInactiveHint": "汉" * 120}},
            }
        )
        self.assertEqual(_validate(valid), [])

        bad = copy.deepcopy(valid)
        bad["i18n"]["en-US"]["rightSideInactiveHint"] = "A" * 121
        bad["i18n"]["locales"]["zh-CN"]["rightSideInactiveHint"] = "包含 <b>HTML</b>\n与换行"
        errs = _validate(bad)
        self.assertTrue(any("i18n['en-US'].rightSideInactiveHint" in e and "120" in e for e in errs), errs)
        self.assertTrue(any("i18n.locales['zh-CN'].rightSideInactiveHint" in e and "HTML" in e for e in errs), errs)
        self.assertTrue(any("i18n.locales['zh-CN'].rightSideInactiveHint" in e and "控制字符" in e for e in errs), errs)

        non_str = _base_manifest(i18n={"en-US": {"rightSideInactiveHint": 42}})
        errs_ns = _validate(non_str)
        self.assertTrue(any("rightSideInactiveHint" in e and "字符串" in e for e in errs_ns), errs_ns)


if __name__ == "__main__":
    unittest.main()
