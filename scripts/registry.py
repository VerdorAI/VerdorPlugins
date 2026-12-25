#!/usr/bin/env python3
"""VerdorPlugins 市场校验器与索引构建器（零外部依赖，对齐 VerdorDaemon manifest.go）。"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import stat
import sys
from pathlib import Path
from typing import Any

from market_registry import (
    build_market_snapshot,
    collect_curated_market_entries,
    load_advisories,
    scan_secrets,
)

ROOT = Path(__file__).resolve().parent.parent

PLUGIN_ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,47}$")
TOOL_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
ARTIFACT_TYPE_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{1,47}$")
ABILITY_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*@v[1-9][0-9]*$")
SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$")
RESERVED_PREFIXES = ("verdor-", "core-", "builtin-", "system-")
BUILTIN_ARTIFACT_TYPES = {"document", "web"}
ARTIFACT_VIEWER_KINDS = {"sdui", "iframe", "fallback"}
ARTIFACT_TYPE_ALLOWED_KEYS = {
    "typeName",
    "displayName",
    "description",
    "formatVersion",
    "entryFile",
    "guidance",
    "references",
    "viewer",
}
ARTIFACT_REF_ALLOWED_KEYS = {"name", "title", "content", "path"}
ALLOWED_ARTIFACT_PERMISSIONS = {
    "artifact:read",
    "artifact:write",
    "artifact:comment",
}

PROVIDES_ABILITIES = {
    "ai.tools@v1",
    "ui.right_side@v1",
    "ui.sdui@v1",
    "ui.iframe@v1",
    "ui.tui_canvas@v1",
    "link.card@v1",
    "board.status@v1",
    "command.slash@v1",
    "context.mention@v1",
    "git.commit_message@v1",
    "artifact.type@v1",
}

USES_ABILITIES = {
    "host.http@v1",
    "host.secret@v1",
    "host.session@v1",
    "host.ui_effect@v1",
    "host.storage@v1",
    "host.session_read@v1",
    "host.session_delivery@v1",
    "host.workspace@v1",
    "host.git@v1",
    "host.project@v1",
    "host.usage@v1",
    "host.catalog@v1",
    "host.events@v1",
    "host.artifact@v1",
    "host.auth@v1",
}

FIXED_PERMISSIONS = {
    "ui:open_tab",
    "ui:open_sheet",
    "ui:sheet",
    "ui:toast",
    "ui:compose_quote",
    "ui:navigate",
    "auth:account",
    "storage:own",
    "session:send",
    "session:read",
    "session:context",
    "session:state",
    "session:list",
    "session:recap",
    "session:commands",
    "subsession:read",
    "session:deliver",
    "session:delivery_read",
    "session:queue_read",
    "project:read",
    "workspace:list",
    "workspace:read",
    "workspace:mention",
    "workspace:write",
    "workspace:create",
    "git:status",
    "git:diff",
    "git:history",
    "git:worktrees",
    "git:stage",
    "git:commit",
    "git:worktree_create",
    "usage:project",
    "usage:global",
    "quota:read",
    "quota:refresh",
    "catalog:read",
    "skills:list",
    "skills:read",
    "mcp:catalog",
    "background:status",
    "events:session",
    "events:runtime",
    "events:turn",
    "events:delivery",
    "events:subsession",
    "events:workspace",
    "events:project",
    "events:quota",
    "events:catalog",
    "events:background",
    "events:approval",
    "artifact:read",
    "artifact:write",
    "artifact:comment",
}
NETWORK_PERM_RE = re.compile(r"^network:[a-zA-Z0-9.-]+(:[0-9]+)?$")
SECRET_PERM_RE = re.compile(r"^secret:[a-zA-Z0-9_.-]+$")

VALID_PLATFORMS = {
    "any",
    "darwin/arm64",
    "darwin/amd64",
    "linux/amd64",
    "linux/arm64",
    "windows/amd64",
}

MIN_SHEET_RATIO = 0.45
MAX_SHEET_RATIO = 0.80
MAX_REGISTERED_VIEWS = 16
MAX_OPTIMISTIC_TEMPLATE_BYTES = 256
HOST_PROTOCOL_VERSION = 1


def _rel_label(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def load_json(path: Path, root: Path | None = None) -> Any:
    base = root if root is not None else ROOT
    label = _rel_label(path, base)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{label} 必须是常规文件（禁止符号链接）")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{label} JSON 解析失败: {exc}") from exc


def check_no_symlinks(plugin_dir: Path, root: Path | None = None) -> list[str]:
    base = root if root is not None else ROOT
    errs: list[str] = []
    if plugin_dir.is_symlink():
        errs.append(f"{_rel_label(plugin_dir, base)}: 目录本身不能是符号链接")
        return errs
    for item in plugin_dir.rglob("*"):
        if item.is_symlink():
            errs.append(f"{_rel_label(item, base)}: 禁止包含符号链接")
    return errs


def has_symlink_in_relative_path(base_dir: Path, rel_path: str) -> bool:
    """检查插件目录自身以及相对路径的每一级路径段是否包含符号链接。"""
    if base_dir.is_symlink():
        return True
    cur = base_dir
    for part in Path(rel_path).parts:
        cur = cur / part
        if cur.is_symlink():
            return True
    return False


def is_safe_relative(rel_path: str) -> bool:
    if not isinstance(rel_path, str):
        return False
    trimmed = rel_path.strip()
    if not trimmed or trimmed.startswith("/") or "\\" in trimmed or "\x00" in trimmed:
        return False
    if len(trimmed) >= 2 and trimmed[1] == ":" and trimmed[0].isalpha():
        return False
    parts = Path(trimmed).parts
    return ".." not in parts


def is_reserved_artifact_type_name(type_name: str) -> bool:
    lower = type_name.strip().lower()
    if lower in BUILTIN_ARTIFACT_TYPES:
        return True
    return any(lower.startswith(prefix) for prefix in RESERVED_PREFIXES)


def validate_manifest(
    plugin_dir: Path,
    manifest: dict[str, Any],
    allow_reserved: bool,
    check_local_ui: bool,
    root: Path | None = None,
) -> list[str]:
    base = root if root is not None else ROOT
    errs: list[str] = []
    try:
        rel = plugin_dir.relative_to(base)
    except ValueError:
        rel = Path(plugin_dir.name)

    if manifest.get("schemaVersion") != 1:
        errs.append(f"{rel}/manifest.json: schemaVersion 必须为 1")

    pid = manifest.get("id", "")
    if not isinstance(pid, str) or not PLUGIN_ID_RE.match(pid):
        errs.append(f"{rel}/manifest.json: id {pid!r} 必须匹配 {PLUGIN_ID_RE.pattern}")
    elif pid != plugin_dir.name:
        errs.append(f"{rel}/manifest.json: id {pid!r} 与目录名 {plugin_dir.name!r} 不一致")

    if isinstance(pid, str) and not allow_reserved and any(pid.startswith(p) for p in RESERVED_PREFIXES):
        errs.append(f"{rel}/manifest.json: id {pid!r} 禁止使用官方保留前缀 {RESERVED_PREFIXES}")

    ver = manifest.get("version")
    if ver is not None and (not isinstance(ver, str) or not SEMVER_RE.match(ver)):
        errs.append(f"{rel}/manifest.json: version {ver!r} 必须为合法语义化版本号")

    runtime = manifest.get("runtime")
    runtime_kind: str | None = None
    if not isinstance(runtime, dict):
        errs.append(f"{rel}/manifest.json: 缺少 runtime 对象")
    else:
        kind = runtime.get("kind")
        runtime_kind = kind if isinstance(kind, str) else None
        if kind in ("grpc", "wasm"):
            entry = runtime.get("entrypoint", "")
            if not isinstance(entry, str) or not entry.strip():
                errs.append(f"{rel}/manifest.json: runtime.kind={kind!r} 时必须声明 runtime.entrypoint")
            elif not is_safe_relative(entry):
                errs.append(f"{rel}/manifest.json: runtime.entrypoint {entry!r} 必须为安全相对路径")
        elif kind == "mcp":
            if not isinstance(runtime.get("mcpServer"), str) or not runtime["mcpServer"].strip():
                errs.append(f"{rel}/manifest.json: runtime.kind='mcp' 时必须声明 runtime.mcpServer")
        elif kind == "assets":
            # 纯静态 Skill / 提示词资产包（可选附带内联 mcpServers），无需 entrypoint 或 mcpServer。
            pass
        elif kind == "builtin":
            if not allow_reserved:
                errs.append(f"{rel}/manifest.json: runtime.kind='builtin' 仅允许官方内置插件通道")
        else:
            errs.append(f"{rel}/manifest.json: 不支持的 runtime.kind={kind!r}")

        min_proto = runtime.get("minHostProtocol", 1)
        if isinstance(min_proto, bool) or not isinstance(min_proto, int) or min_proto < 1 or min_proto > HOST_PROTOCOL_VERSION:
            errs.append(f"{rel}/manifest.json: runtime.minHostProtocol={min_proto!r} 超出当前支持版本 {HOST_PROTOCOL_VERSION}")

    abilities = manifest.get("abilities")
    provides_list: list[str] = []
    uses_list: list[str] = []
    if not isinstance(abilities, dict):
        errs.append(f"{rel}/manifest.json: 缺少 abilities 对象")
    else:
        provides = abilities.get("provides", [])
        uses = abilities.get("uses", [])
        if not isinstance(provides, list) or not isinstance(uses, list):
            errs.append(f"{rel}/manifest.json: abilities.provides 与 uses 必须为数组")
        else:
            for ab in provides:
                if not isinstance(ab, str) or not ABILITY_RE.match(ab):
                    errs.append(f"{rel}/manifest.json: 非法 provides ability {ab!r}")
                elif ab in USES_ABILITIES:
                    errs.append(f"{rel}/manifest.json: {ab!r} 属于 uses 能力，不能放入 provides")
                elif ab not in PROVIDES_ABILITIES:
                    errs.append(f"{rel}/manifest.json: 未知 provides ability {ab!r}")
                else:
                    provides_list.append(ab)
            for ab in uses:
                if not isinstance(ab, str) or not ABILITY_RE.match(ab):
                    errs.append(f"{rel}/manifest.json: 非法 uses ability {ab!r}")
                elif ab in PROVIDES_ABILITIES:
                    errs.append(f"{rel}/manifest.json: {ab!r} 属于 provides 能力，不能放入 uses")
                elif ab not in USES_ABILITIES:
                    errs.append(f"{rel}/manifest.json: 未知 uses ability {ab!r}")
                else:
                    uses_list.append(ab)

    # spec/0005 §4.3：严禁 mcp / assets 运行时声明 artifact.type@v1 或 host.artifact@v1。
    if runtime_kind in ("mcp", "assets"):
        if "artifact.type@v1" in provides_list:
            errs.append(
                f"{rel}/manifest.json: runtime.kind={runtime_kind!r} 严禁声明 artifact.type@v1（仅允许 grpc 或 wasm 运行时）"
            )
        if "host.artifact@v1" in uses_list:
            errs.append(
                f"{rel}/manifest.json: runtime.kind={runtime_kind!r} 严禁声明 host.artifact@v1（仅允许 grpc 或 wasm 运行时）"
            )

    if "artifact_types" in manifest:
        errs.append(f"{rel}/manifest.json: 请使用 camelCase 字段名 'artifactTypes'，禁止使用 'artifact_types'")

    artifact_types = manifest.get("artifactTypes")
    if "artifact.type@v1" in provides_list:
        if not isinstance(artifact_types, list) or len(artifact_types) == 0:
            errs.append(f"{rel}/manifest.json: 声明 artifact.type@v1 时必须包含至少一个合法的 artifactTypes 项")

    if artifact_types is not None:
        if not isinstance(artifact_types, list):
            errs.append(f"{rel}/manifest.json: artifactTypes 必须为数组")
        else:
            seen_type_names: set[str] = set()
            for idx, item in enumerate(artifact_types):
                if not isinstance(item, dict):
                    errs.append(f"{rel}/manifest.json: artifactTypes[{idx}] 必须为对象")
                    continue
                extra_keys = sorted(set(item.keys()) - ARTIFACT_TYPE_ALLOWED_KEYS)
                if extra_keys:
                    errs.append(
                        f"{rel}/manifest.json: artifactTypes[{idx}] 包含未允许字段 {extra_keys!r}（须严格使用 camelCase 契约字段）"
                    )

                tname = item.get("typeName")
                if not isinstance(tname, str) or not ARTIFACT_TYPE_NAME_RE.match(tname):
                    errs.append(
                        f"{rel}/manifest.json: artifactTypes[{idx}].typeName {tname!r} 必须匹配 {ARTIFACT_TYPE_NAME_RE.pattern}"
                    )
                    if isinstance(tname, str) and tname.strip():
                        tname_norm = tname.strip().lower()
                        if tname_norm in seen_type_names:
                            errs.append(f"{rel}/manifest.json: artifactTypes 存在重复的 typeName {tname_norm!r}")
                        seen_type_names.add(tname_norm)
                else:
                    if is_reserved_artifact_type_name(tname):
                        errs.append(
                            f"{rel}/manifest.json: artifactTypes[{idx}].typeName {tname!r} 禁止覆盖内置 document/web 或使用官方保留前缀 {RESERVED_PREFIXES}"
                        )
                    tname_norm = tname.strip().lower()
                    if tname_norm in seen_type_names:
                        errs.append(f"{rel}/manifest.json: artifactTypes 存在重复的 typeName {tname_norm!r}")
                    seen_type_names.add(tname_norm)

                dname = item.get("displayName")
                if dname is not None and (not isinstance(dname, str) or not dname.strip()):
                    errs.append(f"{rel}/manifest.json: artifactTypes[{idx}].displayName 必须为非空字符串")

                desc = item.get("description")
                if desc is not None and not isinstance(desc, str):
                    errs.append(f"{rel}/manifest.json: artifactTypes[{idx}].description 必须为字符串")

                fmt_ver = item.get("formatVersion")
                if fmt_ver is not None and (isinstance(fmt_ver, bool) or not isinstance(fmt_ver, int) or fmt_ver < 1):
                    errs.append(f"{rel}/manifest.json: artifactTypes[{idx}].formatVersion {fmt_ver!r} 必须为正整数")

                entry_file = item.get("entryFile")
                if entry_file is not None:
                    if not isinstance(entry_file, str) or not is_safe_relative(entry_file):
                        errs.append(
                            f"{rel}/manifest.json: artifactTypes[{idx}].entryFile {entry_file!r} 必须为无路径穿越的安全相对路径"
                        )
                    else:
                        normalized_entry = entry_file.strip().removeprefix("./").lower()
                        if normalized_entry.startswith("_verdor"):
                            errs.append(
                                f"{rel}/manifest.json: artifactTypes[{idx}].entryFile {entry_file!r} 禁止使用保留前缀 '_verdor'"
                            )

                guidance = item.get("guidance")
                if guidance is not None and not isinstance(guidance, str):
                    errs.append(f"{rel}/manifest.json: artifactTypes[{idx}].guidance 必须为字符串")

                viewer = item.get("viewer")
                if viewer is not None:
                    if not isinstance(viewer, dict):
                        errs.append(f"{rel}/manifest.json: artifactTypes[{idx}].viewer 必须为对象")
                    else:
                        extra_viewer_keys = sorted(set(viewer.keys()) - {"kind"})
                        if extra_viewer_keys:
                            errs.append(
                                f"{rel}/manifest.json: artifactTypes[{idx}].viewer 包含未允许字段 {extra_viewer_keys!r}"
                            )
                        vkind = viewer.get("kind")
                        if vkind is not None and vkind not in ARTIFACT_VIEWER_KINDS:
                            errs.append(
                                f"{rel}/manifest.json: artifactTypes[{idx}].viewer.kind={vkind!r} 仅允许 {sorted(ARTIFACT_VIEWER_KINDS)}"
                            )

                refs = item.get("references")
                if refs is not None:
                    if not isinstance(refs, list):
                        errs.append(f"{rel}/manifest.json: artifactTypes[{idx}].references 必须为数组")
                    else:
                        seen_refs: set[str] = set()
                        for ridx, ref in enumerate(refs):
                            if not isinstance(ref, dict):
                                errs.append(f"{rel}/manifest.json: artifactTypes[{idx}].references[{ridx}] 必须为对象")
                                continue
                            extra_ref_keys = sorted(set(ref.keys()) - ARTIFACT_REF_ALLOWED_KEYS)
                            if extra_ref_keys:
                                errs.append(
                                    f"{rel}/manifest.json: artifactTypes[{idx}].references[{ridx}] 包含未允许字段 {extra_ref_keys!r}"
                                )
                            rname = ref.get("name")
                            if not isinstance(rname, str) or not rname.strip():
                                errs.append(
                                    f"{rel}/manifest.json: artifactTypes[{idx}].references[{ridx}].name 必须为非空字符串"
                                )
                            else:
                                if rname in seen_refs:
                                    errs.append(
                                        f"{rel}/manifest.json: artifactTypes[{idx}].references 存在重复的 name {rname!r}"
                                    )
                                seen_refs.add(rname)
                            rtitle = ref.get("title")
                            if rtitle is not None and (not isinstance(rtitle, str) or not rtitle.strip()):
                                errs.append(
                                    f"{rel}/manifest.json: artifactTypes[{idx}].references[{ridx}].title 必须为非空字符串"
                                )
                            rcontent = ref.get("content")
                            if rcontent is not None and not isinstance(rcontent, str):
                                errs.append(
                                    f"{rel}/manifest.json: artifactTypes[{idx}].references[{ridx}].content 必须为字符串"
                                )
                            rpath = ref.get("path")
                            if rpath is not None:
                                if not isinstance(rpath, str) or not is_safe_relative(rpath):
                                    errs.append(
                                        f"{rel}/manifest.json: artifactTypes[{idx}].references[{ridx}].path {rpath!r} 必须为无路径穿越的安全相对路径"
                                    )
                                elif check_local_ui:
                                    plugin_root = plugin_dir.resolve()
                                    ref_raw = plugin_dir / rpath
                                    is_symlink = has_symlink_in_relative_path(plugin_dir, rpath)
                                    escaped = False
                                    try:
                                        ref_target = ref_raw.resolve()
                                        ref_target.relative_to(plugin_root)
                                    except (ValueError, OSError, RuntimeError):
                                        escaped = True
                                        errs.append(
                                            f"{rel}/manifest.json: artifactTypes[{idx}].references[{ridx}].path {rpath!r} 逃逸插件目录"
                                        )
                                    if is_symlink:
                                        errs.append(
                                            f"{rel}/manifest.json: artifactTypes[{idx}].references[{ridx}].path {rpath!r} 禁止为符号链接或经由符号链接访问"
                                        )
                                    elif not escaped:
                                        try:
                                            st = ref_raw.lstat()
                                        except FileNotFoundError:
                                            errs.append(
                                                f"{rel}/manifest.json: artifactTypes[{idx}].references[{ridx}].path 指向的参考文件缺失 {rpath!r}"
                                            )
                                        except OSError as exc:
                                            errs.append(
                                                f"{rel}/manifest.json: artifactTypes[{idx}].references[{ridx}].path 无法访问参考文件 {rpath!r}: {exc}"
                                            )
                                        else:
                                            if not stat.S_ISREG(st.st_mode):
                                                errs.append(
                                                    f"{rel}/manifest.json: artifactTypes[{idx}].references[{ridx}].path 指向的路径必须为常规文件 {rpath!r}"
                                                )

    permissions = manifest.get("permissions", [])
    if permissions is not None:
        if not isinstance(permissions, list):
            errs.append(f"{rel}/manifest.json: permissions 必须为数组")
        else:
            for perm in permissions:
                if not isinstance(perm, str) or not perm.strip():
                    errs.append(f"{rel}/manifest.json: permissions 含非法空项 {perm!r}")
                elif perm.strip().lower().startswith("events:") and "*" in perm:
                    errs.append(f"{rel}/manifest.json: 禁止使用事件通配符权限 {perm!r}，请声明具体事件域")
                elif perm.strip().lower().startswith("artifact:"):
                    if perm not in ALLOWED_ARTIFACT_PERMISSIONS:
                        errs.append(
                            f"{rel}/manifest.json: 非法产物权限声明 {perm!r}（仅允许 artifact:read、artifact:write、artifact:comment，严禁通配符或 artifact:erase）"
                        )
                elif (
                    perm not in FIXED_PERMISSIONS
                    and not NETWORK_PERM_RE.match(perm)
                    and not SECRET_PERM_RE.match(perm)
                ):
                    errs.append(f"{rel}/manifest.json: 未知或非法权限声明 {perm!r}（须对齐 Daemon 规范权限词典）")

    links = manifest.get("links")
    if links is not None:
        if not isinstance(links, list):
            errs.append(f"{rel}/manifest.json: links 必须为数组")
        else:
            for lidx, lr in enumerate(links):
                if not isinstance(lr, dict):
                    errs.append(f"{rel}/manifest.json: links[{lidx}] 必须为对象")
                    continue
                ovt = lr.get("openViewIdTemplate")
                if ovt is not None:
                    if not isinstance(ovt, str):
                        errs.append(f"{rel}/manifest.json: links[{lidx}].openViewIdTemplate 必须为字符串")
                    elif len(ovt.encode("utf-8")) > MAX_OPTIMISTIC_TEMPLATE_BYTES:
                        errs.append(
                            f"{rel}/manifest.json: links[{lidx}].openViewIdTemplate 超过 {MAX_OPTIMISTIC_TEMPLATE_BYTES} 字节上限"
                        )
                osheet = lr.get("openSheet")
                if osheet is not None and not isinstance(osheet, bool):
                    errs.append(f"{rel}/manifest.json: links[{lidx}].openSheet 必须为布尔值")

    right_side = manifest.get("rightSide")
    if right_side is not None:
        if not isinstance(right_side, dict):
            errs.append(f"{rel}/manifest.json: rightSide 必须为对象")
        else:
            ui_mode = right_side.get("uiMode")
            if ui_mode is not None and ui_mode not in ("declarative", "html"):
                errs.append(f"{rel}/manifest.json: 非法 rightSide.uiMode={ui_mode!r}")
            chrome_mode = right_side.get("chromeMode")
            if chrome_mode is not None and chrome_mode not in ("default", "edge"):
                errs.append(f"{rel}/manifest.json: 非法 rightSide.chromeMode={chrome_mode!r}（仅允许 default 或 edge）")
            keep_alive = right_side.get("keepAlive")
            if keep_alive is not None and not isinstance(keep_alive, bool):
                errs.append(f"{rel}/manifest.json: rightSide.keepAlive 必须为布尔值")
            views = right_side.get("views")
            if views is not None:
                if not isinstance(views, list):
                    errs.append(f"{rel}/manifest.json: rightSide.views 必须为数组")
                elif len(views) > MAX_REGISTERED_VIEWS:
                    errs.append(f"{rel}/manifest.json: rightSide.views 数量 {len(views)} 超过上限 {MAX_REGISTERED_VIEWS}")
                else:
                    for vidx, view in enumerate(views):
                        if not isinstance(view, dict):
                            errs.append(f"{rel}/manifest.json: rightSide.views[{vidx}] 必须为对象")
                            continue
                        vid = view.get("viewId")
                        if not isinstance(vid, str) or not vid.strip():
                            errs.append(f"{rel}/manifest.json: rightSide.views[{vidx}].viewId 必须为非空字符串")
                        vslot = view.get("slot")
                        if vslot is not None and vslot not in ("compact", "sheet"):
                            errs.append(f"{rel}/manifest.json: rightSide.views[{vidx}].slot={vslot!r} 仅允许 compact 或 sheet")
                        for tkey in ("optimisticTitleTemplate", "optimisticSubtitleTemplate"):
                            tval = view.get(tkey)
                            if tval is not None:
                                if not isinstance(tval, str):
                                    errs.append(f"{rel}/manifest.json: rightSide.views[{vidx}].{tkey} 必须为字符串")
                                elif len(tval.encode("utf-8")) > MAX_OPTIMISTIC_TEMPLATE_BYTES:
                                    errs.append(
                                        f"{rel}/manifest.json: rightSide.views[{vidx}].{tkey} 超过 {MAX_OPTIMISTIC_TEMPLATE_BYTES} 字节上限"
                                    )
            if ui_mode == "html":
                entry_rel = right_side.get("entry") or "./ui/index.html"
                if not is_safe_relative(entry_rel):
                    errs.append(f"{rel}/manifest.json: rightSide.entry {entry_rel!r} 必须为安全相对路径")
                elif check_local_ui:
                    target = (plugin_dir / entry_rel).resolve()
                    try:
                        target.relative_to(plugin_dir.resolve())
                    except ValueError:
                        errs.append(f"{rel}/manifest.json: rightSide.entry {entry_rel!r} 逃逸插件目录")
                    else:
                        if not target.is_file():
                            errs.append(f"{rel}/manifest.json: html 入口文件缺失 {entry_rel!r}")

            sheet = right_side.get("sheet")
            if isinstance(sheet, dict):
                policy = sheet.get("policy")
                if policy is not None and policy not in ("locked-compact", "sheet-on-select", "sheet-on-open"):
                    errs.append(f"{rel}/manifest.json: 非法 rightSide.sheet.policy={policy!r}")
                ratio = sheet.get("defaultWidthRatio")
                if ratio is not None:
                    if not isinstance(ratio, (int, float)) or ratio < MIN_SHEET_RATIO or ratio > MAX_SHEET_RATIO:
                        errs.append(
                            f"{rel}/manifest.json: rightSide.sheet.defaultWidthRatio={ratio!r} 必须位于 [{MIN_SHEET_RATIO}, {MAX_SHEET_RATIO}]"
                        )

    tools = manifest.get("tools", [])
    if tools is not None:
        if not isinstance(tools, list):
            errs.append(f"{rel}/manifest.json: tools 必须为数组")
        else:
            for tool in tools:
                if not isinstance(tool, dict):
                    errs.append(f"{rel}/manifest.json: tools 元素必须为对象")
                    continue
                tname = tool.get("name", "")
                if not isinstance(tname, str) or not TOOL_NAME_RE.match(tname):
                    errs.append(f"{rel}/manifest.json: 非法 tool.name={tname!r}")
                if not isinstance(tool.get("description"), str) or not tool["description"].strip():
                    errs.append(f"{rel}/manifest.json: tool {tname!r} 缺少 description")

    return errs


def validate_listing(
    plugin_dir: Path,
    listing: dict[str, Any],
    manifest: dict[str, Any],
    expected_channel: str,
    valid_categories: set[str],
    root: Path | None = None,
) -> list[str]:
    base = root if root is not None else ROOT
    errs: list[str] = []
    rel = _rel_label(plugin_dir, base)

    required_fields = (
        "schemaVersion",
        "id",
        "name",
        "summary",
        "channel",
        "categories",
        "author",
        "license",
        "repository",
        "verified",
        "installable",
        "source",
        "manifestPath",
    )
    for field in required_fields:
        if field not in listing:
            errs.append(f"{rel}/listing.json: 缺少必填字段 {field!r}")

    if listing.get("schemaVersion") != 1:
        errs.append(f"{rel}/listing.json: schemaVersion 必须为 1")

    pid = listing.get("id")
    if pid != plugin_dir.name or pid != manifest.get("id"):
        errs.append(f"{rel}/listing.json: id {pid!r} 必须与目录名及 manifest.json 一致")

    channel = listing.get("channel")
    if channel != expected_channel:
        errs.append(f"{rel}/listing.json: channel 应为 {expected_channel!r}，实际为 {channel!r}")

    cats = listing.get("categories")
    if not isinstance(cats, list) or not cats:
        errs.append(f"{rel}/listing.json: categories 必须为非空数组")
    else:
        for c in cats:
            if c not in valid_categories:
                errs.append(f"{rel}/listing.json: 未知分类 {c!r}")

    platforms = listing.get("platforms")
    if platforms is not None:
        if not isinstance(platforms, list) or any(p not in VALID_PLATFORMS for p in platforms):
            errs.append(f"{rel}/listing.json: platforms 包含非法值 {platforms!r}")

    repo = listing.get("repository", "")
    if not isinstance(repo, str) or not repo.startswith("https://"):
        errs.append(f"{rel}/listing.json: repository 必须为 https:// 链接")

    if listing.get("manifestPath") != "./manifest.json":
        errs.append(f"{rel}/listing.json: manifestPath 必须固定为 './manifest.json'")

    source = listing.get("source")
    if not isinstance(source, dict):
        errs.append(f"{rel}/listing.json: source 必须为对象")
    else:
        stype = source.get("type")
        if expected_channel == "builtin":
            if stype != "builtin" or listing.get("installable") is not False:
                errs.append(f"{rel}/listing.json: builtin 通道必须设置 source.type='builtin' 且 installable=false")
        elif expected_channel == "official":
            if stype not in ("monorepo", "external"):
                errs.append(f"{rel}/listing.json: official 通道 source.type 必须为 monorepo 或 external")
        elif expected_channel == "community":
            if stype not in ("external", "monorepo"):
                errs.append(f"{rel}/listing.json: community 通道 source.type 必须为 external 或 monorepo")
            if listing.get("verified") is True:
                # 社区插件默认 verified=false，除非官方人工审计后显式置 true
                pass

    return errs


def discover_plugin_dirs(root: Path | None = None) -> list[tuple[str, Path]]:
    base = root if root is not None else ROOT
    discovered: list[tuple[str, Path]] = []

    builtin_root = base / "official" / "builtin-catalog"
    if builtin_root.is_dir():
        for child in sorted(builtin_root.iterdir()):
            if child.is_dir() and not child.name.startswith("."):
                discovered.append(("builtin", child))

    official_root = base / "official"
    if official_root.is_dir():
        for child in sorted(official_root.iterdir()):
            if child.is_dir() and not child.name.startswith(".") and child.name != "builtin-catalog":
                discovered.append(("official", child))

    community_root = base / "community"
    if community_root.is_dir():
        for child in sorted(community_root.iterdir()):
            if child.is_dir() and not child.name.startswith("."):
                discovered.append(("community", child))

    return discovered


def collect_and_validate(root: Path | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    base = root if root is not None else ROOT
    errors: list[str] = []
    entries: list[dict[str, Any]] = []
    seen_ids: dict[str, Path] = {}
    seen_artifact_types: dict[str, tuple[str, Path]] = {}

    categories_data = load_json(base / "registry" / "categories.json", root=base)
    valid_categories = {c["id"] for c in categories_data.get("categories", [])}

    for expected_channel, plugin_dir in discover_plugin_dirs(root=base):
        rel = plugin_dir.relative_to(base)
        errors.extend(check_no_symlinks(plugin_dir, root=base))

        readme_path = plugin_dir / "README.md"
        if not readme_path.is_file():
            errors.append(f"{rel}: 缺少 README.md")

        try:
            listing = load_json(plugin_dir / "listing.json", root=base)
            manifest = load_json(plugin_dir / "manifest.json", root=base)
        except ValueError as exc:
            errors.append(str(exc))
            continue

        errors.extend(scan_secrets((plugin_dir / "listing.json").read_text(encoding="utf-8"), f"{rel}/listing.json"))
        errors.extend(scan_secrets((plugin_dir / "manifest.json").read_text(encoding="utf-8"), f"{rel}/manifest.json"))

        allow_reserved = expected_channel == "builtin"
        check_local_ui = listing.get("source", {}).get("type") == "monorepo"

        errors.extend(
            validate_manifest(
                plugin_dir,
                manifest,
                allow_reserved=allow_reserved,
                check_local_ui=check_local_ui,
                root=base,
            )
        )
        errors.extend(validate_listing(plugin_dir, listing, manifest, expected_channel, valid_categories, root=base))

        pid = listing.get("id", "")
        if pid in seen_ids:
            errors.append(f"重复的插件 ID {pid!r}: {seen_ids[pid].relative_to(base)} 与 {rel}")
        else:
            seen_ids[pid] = plugin_dir

        artifact_types = manifest.get("artifactTypes")
        if isinstance(artifact_types, list):
            local_seen_types: set[str] = set()
            for item in artifact_types:
                if not isinstance(item, dict):
                    continue
                tname = item.get("typeName")
                if not isinstance(tname, str) or not tname.strip():
                    continue
                normalized_type = tname.strip().lower()
                if normalized_type in local_seen_types:
                    continue
                local_seen_types.add(normalized_type)
                if normalized_type in seen_artifact_types:
                    prev_pid, prev_dir = seen_artifact_types[normalized_type]
                    errors.append(
                        f"重复的产物类型 artifactTypes[].typeName {normalized_type!r}: "
                        f"插件 {prev_pid!r}（{prev_dir.relative_to(base)}）与插件 {pid!r}（{rel}）冲突"
                    )
                else:
                    seen_artifact_types[normalized_type] = (str(pid), plugin_dir)

        manifest_raw = (plugin_dir / "manifest.json").read_bytes()
        manifest_sha256 = hashlib.sha256(manifest_raw).hexdigest()

        entries.append(
            {
                "id": pid,
                "name": listing.get("name"),
                "summary": listing.get("summary"),
                "version": manifest.get("version", "0.1.0"),
                "channel": listing.get("channel"),
                "verified": listing.get("verified"),
                "installable": listing.get("installable"),
                "categories": listing.get("categories", []),
                "tags": listing.get("tags", []),
                "runtimeKind": manifest.get("runtime", {}).get("kind"),
                "abilities": manifest.get("abilities", {}),
                "permissions": manifest.get("permissions", []),
                "platforms": listing.get("platforms", ["any"]),
                "author": listing.get("author"),
                "license": listing.get("license"),
                "repository": listing.get("repository"),
                "homepage": listing.get("homepage"),
                "source": listing.get("source"),
                "entryPath": rel.as_posix(),
                "manifestSha256": manifest_sha256,
            }
        )

    channel_rank = {"builtin": 0, "official": 1, "community": 2}
    entries.sort(key=lambda item: (channel_rank.get(item["channel"], 9), item["id"]))
    return entries, errors


def build_index_document(entries: list[dict[str, Any]], root: Path | None = None) -> dict[str, Any]:
    base = root if root is not None else ROOT
    categories_data = load_json(base / "registry" / "categories.json", root=base)
    counts = {"builtin": 0, "official": 0, "community": 0}
    for item in entries:
        ch = item.get("channel", "")
        if ch in counts:
            counts[ch] += 1

    return {
        "schemaVersion": 1,
        "registry": "VerdorPlugins",
        "homepage": "https://github.com/VerdorAI/VerdorPlugins",
        "stats": {
            "total": len(entries),
            **counts,
        },
        "categories": categories_data.get("categories", []),
        "plugins": entries,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="VerdorPlugins registry validator and index builder")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate", help="Validate all plugin listings and manifests")
    build_parser = sub.add_parser("build", help="Generate registry/index.json")
    build_parser.add_argument("--check", action="store_true", help="Fail if registry/index.json is out of date")

    args = parser.parse_args()
    entries, errors = collect_and_validate()
    categories_data = load_json(ROOT / "registry" / "categories.json")
    valid_categories = {c["id"] for c in categories_data.get("categories", [])}
    curated_items, market_errors = collect_curated_market_entries(valid_categories, root=ROOT)
    advisories, adv_errors = load_advisories(root=ROOT)
    errors.extend(market_errors)
    errors.extend(adv_errors)

    if errors:
        print("校验失败，发现以下问题：", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    if args.cmd == "validate":
        print(
            f"校验通过：共核验 {len(entries)} 个插件条目（builtin/official/community）与 {len(curated_items)} 个双区精选市场条目。"
        )
        return 0

    index_path = ROOT / "registry" / "index.json"
    rendered = json.dumps(build_index_document(entries), ensure_ascii=False, indent=2) + "\n"

    market_index_path = ROOT / "registry" / "verdor-market.index.json"
    market_doc = build_market_snapshot(entries, curated_items, advisories, root=ROOT)
    market_rendered = json.dumps(market_doc, ensure_ascii=False, indent=2) + "\n"

    if args.check:
        stale: list[str] = []
        if not index_path.is_file() or index_path.read_text(encoding="utf-8") != rendered:
            stale.append("registry/index.json")
        if not market_index_path.is_file() or market_index_path.read_text(encoding="utf-8") != market_rendered:
            stale.append("registry/verdor-market.index.json")
        if stale:
            print(f"{', '.join(stale)} 不是最新状态，请执行 `make build-index` 更新。", file=sys.stderr)
            return 1
        print(
            f"索引一致性检查通过（legacy={len(entries)} 条，verdor-market.v1={len(market_doc['items'])} 条）。"
        )
        return 0

    index_path.write_text(rendered, encoding="utf-8")
    market_index_path.write_text(market_rendered, encoding="utf-8")
    print(
        f"已生成 {index_path.relative_to(ROOT)}（{len(entries)} 条）与 {market_index_path.relative_to(ROOT)}（{len(market_doc['items'])} 条）。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
