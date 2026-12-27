#!/usr/bin/env python3
"""VerdorPlugins 开放 RSide v2 蓝图、host.auth@v1 与链接直开契约对齐测试（spec/0005 · design/0078 v2）。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import registry as reg


class OpenRSideV2SchemaAlignmentTest(unittest.TestCase):
    def test_schema_and_validator_accept_host_auth_and_rside_v2_blueprint(self) -> None:
        schema = json.loads((reg.ROOT / "schemas" / "manifest.schema.json").read_text(encoding="utf-8"))
        self.assertIn("host.auth@v1", schema["properties"]["abilities"]["properties"]["uses"]["items"]["enum"])
        perm_enum = schema["properties"]["permissions"]["items"]["oneOf"][0]["enum"]
        for perm in ("auth:account", "git:history", "ui:navigate", "ui:sheet", "session:read"):
            self.assertIn(perm, perm_enum)

        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td) / "demo-workbench"
            pdir.mkdir()
            manifest = {
                "schemaVersion": 1,
                "id": "demo-workbench",
                "version": "0.2.0",
                "runtime": {"kind": "grpc", "entrypoint": "./bin/plugin-server", "minHostProtocol": 1},
                "abilities": {
                    "provides": ["ui.right_side@v1", "ui.sdui@v1", "link.card@v1", "board.status@v1"],
                    "uses": ["host.auth@v1", "host.git@v1", "host.ui_effect@v1"],
                },
                "permissions": ["auth:account", "git:history", "ui:navigate", "ui:sheet"],
                "links": [
                    {
                        "id": "demo-item",
                        "patterns": ["https://example.com/items/{id}"],
                        "openViewIdTemplate": "item-{{id}}",
                        "openSheet": True,
                    }
                ],
                "rightSide": {
                    "register": True,
                    "title": "Demo",
                    "uiMode": "declarative",
                    "chromeMode": "edge",
                    "keepAlive": True,
                    "sheet": {"enabled": True, "policy": "sheet-on-select", "defaultWidthRatio": 0.75},
                    "views": [
                        {"viewId": "main", "slot": "compact", "staleAfterMs": 30000},
                        {
                            "viewId": "item-*",
                            "slot": "sheet",
                            "optimisticTitleTemplate": "#{{id}} {{title}}",
                            "optimisticSubtitleTemplate": "{{branch}}",
                        },
                    ],
                },
            }
            self.assertEqual(
                reg.validate_manifest(pdir, manifest, allow_reserved=False, check_local_ui=False),
                [],
            )

            # 越界校验：chromeMode 非法、views 超过 16 项、模板超过 256 字节均应拦截。
            bad = json.loads(json.dumps(manifest))
            bad["rightSide"]["chromeMode"] = "floating"
            bad["links"][0]["openViewIdTemplate"] = "x" * 260
            errs = reg.validate_manifest(pdir, bad, allow_reserved=False, check_local_ui=False)
            self.assertTrue(any("chromeMode" in e for e in errs), errs)
            self.assertTrue(any("openViewIdTemplate" in e for e in errs), errs)

    def test_builtin_verdor_github_v2_manifest_passes_validator(self) -> None:
        daemon_github = reg.ROOT.parent / "VerdorDaemon" / "plugins" / "github" / "manifest.json"
        if not daemon_github.is_file():
            self.skipTest("同级 VerdorDaemon 仓库不存在")
        manifest = json.loads(daemon_github.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td:
            vdir = Path(td) / "verdor-github"
            vdir.mkdir()
            errs = reg.validate_manifest(vdir, manifest, allow_reserved=True, check_local_ui=False)
            self.assertEqual(errs, [])

    def test_builtin_block_forbidden_for_non_builtin_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td) / "demo-ext"
            pdir.mkdir()
            manifest = {
                "schemaVersion": 1,
                "id": "demo-ext",
                "displayName": "Demo Ext",
                "version": "1.0.0",
                "runtime": {"kind": "assets"},
                "builtin": {"stage": "beta", "defaultEnabled": True},
                "abilities": {"provides": ["ai.tools@v1"], "uses": []},
            }
            errs = reg.validate_manifest(pdir, manifest, allow_reserved=False, check_local_ui=False)
            self.assertTrue(any("builtin" in e for e in errs), errs)

            bad_stage = {
                "schemaVersion": 1,
                "id": "verdor-demo",
                "displayName": "Verdor Demo",
                "version": "1.0.0",
                "runtime": {"kind": "builtin"},
                "builtin": {"stage": "alpha", "defaultEnabled": "yes"},
                "abilities": {"provides": ["ai.tools@v1"], "uses": []},
            }
            bdir = Path(td) / "verdor-demo"
            bdir.mkdir()
            errs2 = reg.validate_manifest(bdir, bad_stage, allow_reserved=True, check_local_ui=False)
            self.assertTrue(any("builtin.stage" in e for e in errs2), errs2)
            self.assertTrue(any("builtin.defaultEnabled" in e for e in errs2), errs2)


if __name__ == "__main__":
    unittest.main()
