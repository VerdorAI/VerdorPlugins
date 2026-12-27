#!/usr/bin/env python3
"""验证 design/0091 独立窗口与自由悬浮表面能力（ui.window@v1 / host.window@v1）的 Schema 与校验器对齐。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from registry import ROOT, validate_manifest


class PluginWindowManifestValidationTest(unittest.TestCase):
    def test_schema_includes_window_abilities_and_permissions(self) -> None:
        manifest_schema = json.loads((ROOT / "schemas/manifest.schema.json").read_text(encoding="utf-8"))
        listing_schema = json.loads((ROOT / "schemas/market-listing.schema.json").read_text(encoding="utf-8"))

        for schema in (manifest_schema, listing_schema):
            provides = schema["properties"]["abilities"]["properties"]["provides"]["items"]["enum"]
            uses = schema["properties"]["abilities"]["properties"]["uses"]["items"]["enum"]
            perms = schema["properties"]["permissions"]["items"]["oneOf"][0]["enum"]
            self.assertIn("ui.window@v1", provides)
            self.assertIn("host.window@v1", uses)
            self.assertIn("window:manage", perms)
            self.assertIn("window:pointer_vector", perms)
            self.assertIn("window:wasm_eval", perms)

        self.assertIn("windows", manifest_schema["properties"])

    def test_valid_dual_preset_window_manifest_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "sample-overlay"
            (pdir / "ui").mkdir(parents=True)
            (pdir / "ui/overlay.html").write_text("<html></html>", encoding="utf-8")
            (pdir / "ui/panel.html").write_text("<html></html>", encoding="utf-8")
            manifest = {
                "schemaVersion": 1,
                "id": "sample-overlay",
                "displayName": "Sample Overlay",
                "version": "1.0.0",
                "runtime": {"kind": "grpc", "entrypoint": "bin/plugin"},
                "abilities": {
                    "provides": ["ui.window@v1", "ui.iframe@v1", "ui.sdui@v1"],
                    "uses": ["host.window@v1"],
                },
                "permissions": ["window:manage", "window:pointer_vector"],
                "windows": [
                    {
                        "windowKey": "hud",
                        "preset": "overlay",
                        "uiMode": "html",
                        "entry": "overlay.html",
                        "autoOpenOnEnable": True,
                        "defaultWidth": 120,
                        "defaultHeight": 130,
                        "transparent": True,
                        "clickThrough": "dynamic_hit_test",
                        "popover": {"enabled": True, "maxWidth": 280, "maxHeight": 160},
                        "mobile": {"mode": "declarative", "viewId": "hud", "liveCapsuleSync": True},
                    },
                    {
                        "windowKey": "console",
                        "preset": "panel",
                        "uiMode": "html",
                        "entry": "panel.html",
                        "allowPopOutFromTab": True,
                        "chromeMode": "standard",
                        "minWidth": 320,
                        "minHeight": 260,
                        "defaultWidth": 520,
                        "defaultHeight": 640,
                        "resizable": True,
                    },
                ],
            }
            errs = validate_manifest(pdir, manifest, allow_reserved=False, check_local_ui=True, root=Path(tmp))
            self.assertEqual(errs, [])

    def test_rejects_overlay_oversize_and_invalid_runtime(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "bad-overlay"
            pdir.mkdir(parents=True)
            manifest = {
                "schemaVersion": 1,
                "id": "bad-overlay",
                "version": "1.0.0",
                "runtime": {"kind": "assets"},
                "abilities": {
                    "provides": ["ui.window@v1", "ui.sdui@v1"],
                    "uses": ["host.window@v1"],
                },
                "windows": [
                    {
                        "windowKey": "huge",
                        "preset": "overlay",
                        "autoOpenOnEnable": True,
                        "defaultWidth": 900,
                        "defaultHeight": 500,
                    },
                    {
                        "windowKey": "second",
                        "preset": "panel",
                        "autoOpenOnEnable": True,
                        "minWidth": 100,
                    },
                ],
            }
            errs = validate_manifest(pdir, manifest, allow_reserved=False, check_local_ui=False, root=Path(tmp))
            joined = "\n".join(errs)
            self.assertIn("host.window@v1", joined)
            self.assertIn("[48, 420]", joined)
            self.assertIn("autoOpenOnEnable=true", joined)
            self.assertIn("280", joined)


if __name__ == "__main__":
    unittest.main()
