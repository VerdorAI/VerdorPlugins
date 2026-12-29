#!/usr/bin/env python3
"""VerdorPlugins tools[] 时间线预投影字段（timelineDefaultTitle / timelineIcon）校验单测（design/0097）。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import registry as reg


def _base_manifest(tools: list[dict]) -> dict:
    return {
        "schemaVersion": 1,
        "id": "demo-timeline-check",
        "displayName": "Timeline Check",
        "version": "1.0.0",
        "runtime": {"kind": "grpc", "entrypoint": "./bin/server", "minHostProtocol": 1},
        "abilities": {"provides": ["ai.tools@v1"], "uses": []},
        "permissions": [],
        "tools": tools,
    }


def _validate(manifest: dict) -> list[str]:
    with tempfile.TemporaryDirectory() as td:
        pdir = Path(td) / "demo-timeline-check"
        pdir.mkdir()
        return reg.validate_manifest(pdir, manifest, allow_reserved=False, check_local_ui=False)


class ToolTimelineManifestValidationTest(unittest.TestCase):
    def test_accepts_valid_timeline_default_title_and_allowlisted_icon(self) -> None:
        errs = _validate(
            _base_manifest(
                [
                    {
                        "name": "get_checks",
                        "description": "Fetch CI checks",
                        "requiresApproval": False,
                        "timelineDefaultTitle": "检查流水线状态",
                        "timelineIcon": "git-pull-request",
                        "inputSchema": {"type": "object"},
                    }
                ]
            )
        )
        self.assertEqual(errs, [])

    def test_rejects_unknown_tool_key(self) -> None:
        errs = _validate(
            _base_manifest(
                [
                    {
                        "name": "get_checks",
                        "description": "Fetch CI checks",
                        "unknownExtraField": True,
                    }
                ]
            )
        )
        self.assertTrue(any("未允许字段" in e and "unknownExtraField" in e for e in errs), errs)

    def test_rejects_non_allowlisted_timeline_icon(self) -> None:
        errs = _validate(
            _base_manifest(
                [
                    {
                        "name": "get_checks",
                        "description": "Fetch CI checks",
                        "timelineIcon": "evil-custom-svg",
                    }
                ]
            )
        )
        self.assertTrue(any("timelineIcon" in e and "白名单" in e for e in errs), errs)

    def test_rejects_blank_or_oversized_timeline_default_title(self) -> None:
        blank_errs = _validate(
            _base_manifest(
                [
                    {
                        "name": "get_checks",
                        "description": "Fetch CI checks",
                        "timelineDefaultTitle": "   ",
                    }
                ]
            )
        )
        self.assertTrue(any("timelineDefaultTitle" in e for e in blank_errs), blank_errs)

        long_errs = _validate(
            _base_manifest(
                [
                    {
                        "name": "get_checks",
                        "description": "Fetch CI checks",
                        "timelineDefaultTitle": "标" * 121,
                    }
                ]
            )
        )
        self.assertTrue(any("timelineDefaultTitle" in e and "120" in e for e in long_errs), long_errs)

    def test_validates_i18n_tool_timeline_titles(self) -> None:
        good = _base_manifest([{"name": "get_checks", "description": "Fetch CI checks"}])
        good["i18n"] = {"zh-CN": {"toolTimelineTitles": {"get_checks": "检查流水线"}}}
        self.assertEqual(_validate(good), [])

        bad = _base_manifest([{"name": "get_checks", "description": "Fetch CI checks"}])
        bad["i18n"] = {"zh-CN": {"toolTimelineTitles": ["not-a-dict"]}}
        errs = _validate(bad)
        self.assertTrue(any("toolTimelineTitles" in e for e in errs), errs)

    def test_schema_enum_matches_registry_allowlist(self) -> None:
        schema_path = Path(__file__).resolve().parent.parent / "schemas" / "manifest.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        icon_enum = set(schema["properties"]["tools"]["items"]["properties"]["timelineIcon"]["enum"])
        self.assertEqual(icon_enum, reg.TIMELINE_ICON_ALLOWLIST)
        self.assertEqual(len(icon_enum), 23)


if __name__ == "__main__":
    unittest.main()
