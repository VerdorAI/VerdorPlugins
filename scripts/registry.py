#!/usr/bin/env python3
"""VerdorPlugins 市场校验器与索引构建器（零外部依赖，对齐 VerdorDaemon manifest.go）。"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import unicodedata
from pathlib import Path
from typing import Any

from market_registry import (
    ABILITY_RE,
    ALLOWED_ARTIFACT_PERMISSIONS,
    FIXED_PERMISSIONS,
    MCP_ID_RE,
    MCP_PERM_RE,
    NETWORK_PERM_RE,
    PROVIDES_ABILITIES,
    SECRET_PERM_RE,
    SHA256_RE,
    USES_ABILITIES,
    build_market_snapshot,
    collect_curated_market_entries,
    has_duplicate_releases_segment,
    is_private_or_loopback_host,
    load_advisories,
    scan_secrets,
    validate_abilities_dict,
    validate_permission_list,
)

ROOT = Path(__file__).resolve().parent.parent

PLUGIN_ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,47}$")
TOOL_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
SETTING_KEY_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
LOCALE_TAG_RE = re.compile(r"^[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8}){0,2}$")
ARTIFACT_TYPE_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{1,47}$")
WINDOW_KEY_RE = re.compile(r"^[a-z][a-z0-9_-]{0,47}$")
SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$")
RESERVED_PREFIXES = ("verdor-", "core-", "builtin-", "system-")
BUILTIN_ARTIFACT_TYPES = {"document", "web"}
ARTIFACT_VIEWER_KINDS = {"sdui", "iframe", "fallback"}
SETTING_VALUE_TYPES = {"string", "boolean", "number", "integer", "select", "secret"}

ALLOWED_MANIFEST_KEYS = {
    "schemaVersion",
    "id",
    "displayName",
    "version",
    "description",
    "icon",
    "i18n",
    "runtime",
    "builtin",
    "skillDirs",
    "mcpServers",
    "abilities",
    "permissions",
    "links",
    "rightSide",
    "windows",
    "tools",
    "slashCommands",
    "settings",
    "artifactTypes",
}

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
MCP_SERVER_ALLOWED_KEYS = {
    "id",
    "name",
    "transport",
    "command",
    "args",
    "cwd",
    "url",
    "headers",
    "env",
    "startupTimeoutSec",
    "toolTimeoutSec",
    "toolApprovalOverrides",
    "enabled",
}
SETTING_ITEM_ALLOWED_KEYS = {
    "key",
    "label",
    "title",
    "description",
    "type",
    "default",
    "defaultValue",
    "required",
    "secret",
    "placeholder",
    "options",
}
SLASH_COMMAND_ALLOWED_KEYS = {"name", "description", "argumentHint"}
TOOL_ALLOWED_KEYS = {
    "name",
    "description",
    "requiresApproval",
    "inputSchema",
    "timelineDefaultTitle",
    "timelineIcon",
    "maxTimeoutSec",
}
TIMELINE_ICON_ALLOWLIST = {
    "puzzle",
    "git-pull-request",
    "git-commit",
    "git-commit-horizontal",
    "git-branch",
    "circle-dot",
    "check-circle",
    "alert-triangle",
    "x-circle",
    "search",
    "file-code",
    "terminal",
    "globe",
    "database",
    "layers",
    "message-square",
    "sparkles",
    "shield",
    "shield-check",
    "play",
    "clock",
    "activity",
    "external-link",
}
MAX_TIMELINE_DEFAULT_TITLE_LEN = 120
WINDOW_BLUEPRINT_ALLOWED_KEYS = {
    "windowKey",
    "preset",
    "title",
    "icon",
    "autoOpenOnEnable",
    "allowPopOutFromTab",
    "uiMode",
    "entry",
    "viewId",
    "staticViewPath",
    "chromeMode",
    "defaultWidth",
    "defaultHeight",
    "minWidth",
    "minHeight",
    "maxWidth",
    "maxHeight",
    "resizable",
    "alwaysOnTop",
    "transparent",
    "clickThrough",
    "snapToEdge",
    "showOnAllWorkspaces",
    "popover",
    "mobile",
    "web",
    "tui",
}
WINDOW_POPOVER_ALLOWED_KEYS = {"enabled", "viewId", "maxWidth", "maxHeight"}
WINDOW_PLATFORM_ALLOWED_KEYS = {"mode", "viewId", "staticViewPath", "liveCapsuleSync"}
MAX_WINDOW_BLUEPRINTS = 8

VALID_PLATFORMS = {
    "any",
    "darwin/arm64",
    "darwin/amd64",
    "linux/amd64",
    "linux/arm64",
    "windows/amd64",
    "windows/arm64",
}

MIN_SHEET_RATIO = 0.45
MAX_SHEET_RATIO = 0.80
MAX_REGISTERED_VIEWS = 16
MAX_OPTIMISTIC_TEMPLATE_BYTES = 256
HOST_PROTOCOL_VERSION = 1

ACTIVATION_CLAUSE_ALLOWED_KEYS = {
    "requiresWorkspace",
    "requiresGitRepo",
    "gitHostKinds",
    "anyWorkspaceFiles",
    "allWorkspaceFiles",
    "requiredSettings",
    "requiredSecrets",
}
ACTIVATION_ALLOWED_KEYS = ACTIVATION_CLAUSE_ALLOWED_KEYS | {
    "contexts",
    "allowArchivedSession",
    "anyOf",
    "dynamicCheck",
    "inactiveHint",
    "inactiveAction",
}
ACTIVATION_CONTEXTS = {"session", "welcome"}
ACTIVATION_GIT_HOST_KINDS = {"github", "gitlab", "gitea", "bitbucket", "local"}
ACTIVATION_INACTIVE_ACTIONS = {"", "select_project", "start_session", "open_settings"}
MAX_ACTIVATION_CONTEXTS = 2
MAX_ACTIVATION_GIT_HOST_KINDS = 8
MAX_ACTIVATION_WORKSPACE_FILES = 16
MAX_ACTIVATION_WORKSPACE_FILE_BYTES = 128
MAX_ACTIVATION_REQUIRED_SETTINGS = 8
MAX_ACTIVATION_REQUIRED_SECRETS = 8
MAX_ACTIVATION_ANY_OF_CLAUSES = 8
MAX_ACTIVATION_INACTIVE_HINT_LEN = 120
ACTIVATION_SETTING_KEY_RE = re.compile(r"^(?:[A-Za-z0-9_.:-]|\{project_id\})+$")
ACTIVATION_SECRET_KEY_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
ACTIVATION_WILDCARD_CHARS = set("*?[]")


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


def is_safe_relative(rel_path: str, *, allow_dot: bool = False) -> bool:
    if not isinstance(rel_path, str):
        return False
    trimmed = rel_path.strip()
    if not trimmed or trimmed.startswith("/") or "\\" in trimmed or "\x00" in trimmed or "://" in trimmed:
        return False
    if len(trimmed) >= 2 and trimmed[1] == ":" and trimmed[0].isalpha():
        return False
    parts = Path(trimmed).parts
    if not allow_dot and len(parts) == 0:
        return False
    return ".." not in parts


def _validate_plugin_relative_target(
    plugin_dir: Path,
    rel_path: str,
    field_label: str,
    *,
    expect_kind: str,
    require_exists: bool,
    allow_dot: bool = False,
) -> list[str]:
    """校验插件目录内相对路径：防 '..' 逃逸、防符号链接，并在本地模式下核验实体文件/目录类型。"""
    errs: list[str] = []
    if not isinstance(rel_path, str) or not is_safe_relative(rel_path, allow_dot=allow_dot):
        errs.append(f"{field_label} {rel_path!r} 必须为无路径穿越的安全相对路径")
        return errs

    trimmed = rel_path.strip()
    is_symlink = has_symlink_in_relative_path(plugin_dir, trimmed)
    escaped = False
    try:
        plugin_root = plugin_dir.resolve()
        resolved_target = (plugin_dir / trimmed).resolve()
        resolved_target.relative_to(plugin_root)
    except (ValueError, OSError, RuntimeError):
        escaped = True
        errs.append(f"{field_label} {rel_path!r} 逃逸插件目录")

    if is_symlink:
        errs.append(f"{field_label} {rel_path!r} 禁止为符号链接或经由符号链接访问")
        return errs

    if require_exists and not escaped:
        raw_target = plugin_dir / trimmed
        try:
            st = raw_target.lstat()
        except FileNotFoundError:
            errs.append(f"{field_label} 指向的本地路径缺失 {rel_path!r}")
        except OSError as exc:
            errs.append(f"{field_label} 无法访问本地路径 {rel_path!r}: {exc}")
        else:
            if expect_kind == "file" and not stat.S_ISREG(st.st_mode):
                errs.append(f"{field_label} 指向的路径必须为常规文件 {rel_path!r}")
            elif expect_kind == "dir" and not stat.S_ISDIR(st.st_mode):
                errs.append(f"{field_label} 指向的路径必须为目录 {rel_path!r}")

    return errs


def is_reserved_artifact_type_name(type_name: str) -> bool:
    lower = type_name.strip().lower()
    if lower in BUILTIN_ARTIFACT_TYPES:
        return True
    return any(lower.startswith(prefix) for prefix in RESERVED_PREFIXES)


def _has_control_char(text: str) -> bool:
    return any(ord(ch) < 0x20 or ord(ch) == 0x7F or unicodedata.category(ch) == "Cc" for ch in text)


def validate_activation_workspace_file_path(path: Any) -> str | None:
    """校验 rightSide.activation 工作区相对文件路径（design/0102），合法返回 None，非法返回原因。"""
    if not isinstance(path, str):
        return "必须为字符串"
    if not path or not path.strip():
        return "不能为空"
    if path != path.strip():
        return "禁止包含首尾空白字符"
    if len(path.encode("utf-8")) > MAX_ACTIVATION_WORKSPACE_FILE_BYTES:
        return f"UTF-8 字节长度超过 {MAX_ACTIVATION_WORKSPACE_FILE_BYTES}"
    if _has_control_char(path):
        return "禁止包含控制字符"
    if "\\" in path:
        return "禁止包含反斜杠 '\\'"
    if path.startswith("/"):
        return "禁止使用绝对路径"
    if len(path) >= 2 and path[0].isascii() and path[0].isalpha() and path[1] == ":":
        return "禁止使用盘符绝对路径"
    if path == "." or path.startswith("./"):
        return "禁止使用前导 './' 或 '.'"
    if any(ch in ACTIVATION_WILDCARD_CHARS for ch in path):
        return "禁止包含通配符 '*?[]'"
    segments = path.split("/")
    if any(seg == "" for seg in segments):
        return "禁止包含空路径段（如 '//' 或尾随 '/'）"
    if any(seg == ".." for seg in segments):
        return "禁止包含 '..' 路径穿越段"
    if any(seg == "." for seg in segments):
        return "禁止包含 '.' 路径段"
    return None


def _validate_inactive_hint_text(val: Any, field_label: str) -> list[str]:
    errs: list[str] = []
    if not isinstance(val, str):
        errs.append(f"{field_label} 必须为字符串")
        return errs
    if len(val) > MAX_ACTIVATION_INACTIVE_HINT_LEN:
        errs.append(f"{field_label} 长度超过 {MAX_ACTIVATION_INACTIVE_HINT_LEN} 个 Unicode 字符")
    if _has_control_char(val):
        errs.append(f"{field_label} 禁止包含控制字符")
    if "<" in val or ">" in val:
        errs.append(f"{field_label} 禁止包含 HTML 标签字符 '<' 或 '>'")
    return errs


def _validate_activation_clause(
    clause: dict[str, Any],
    clabel: str,
    declared_secrets: set[str],
) -> list[str]:
    errs: list[str] = []
    for bfield in ("requiresWorkspace", "requiresGitRepo"):
        bval = clause.get(bfield)
        if bval is not None and not isinstance(bval, bool):
            errs.append(f"{clabel}.{bfield} 必须为布尔值")

    git_hosts = clause.get("gitHostKinds")
    if git_hosts is not None:
        if not isinstance(git_hosts, list):
            errs.append(f"{clabel}.gitHostKinds 必须为数组")
        else:
            if len(git_hosts) > MAX_ACTIVATION_GIT_HOST_KINDS:
                errs.append(f"{clabel}.gitHostKinds 数量 {len(git_hosts)} 超过上限 {MAX_ACTIVATION_GIT_HOST_KINDS}")
            seen_hosts: set[str] = set()
            for hidx, host in enumerate(git_hosts):
                if not isinstance(host, str) or host not in ACTIVATION_GIT_HOST_KINDS:
                    errs.append(
                        f"{clabel}.gitHostKinds[{hidx}]={host!r} 不在允许白名单 {sorted(ACTIVATION_GIT_HOST_KINDS)} 内"
                    )
                elif host in seen_hosts:
                    errs.append(f"{clabel}.gitHostKinds 存在重复项 {host!r}")
                else:
                    seen_hosts.add(host)

    for fkey in ("anyWorkspaceFiles", "allWorkspaceFiles"):
        files = clause.get(fkey)
        if files is not None:
            if not isinstance(files, list):
                errs.append(f"{clabel}.{fkey} 必须为数组")
            else:
                if len(files) > MAX_ACTIVATION_WORKSPACE_FILES:
                    errs.append(f"{clabel}.{fkey} 数量 {len(files)} 超过上限 {MAX_ACTIVATION_WORKSPACE_FILES}")
                for fidx, fpath in enumerate(files):
                    ferr = validate_activation_workspace_file_path(fpath)
                    if ferr is not None:
                        errs.append(f"{clabel}.{fkey}[{fidx}] {fpath!r} 非法：{ferr}")

    req_settings = clause.get("requiredSettings")
    if req_settings is not None:
        if not isinstance(req_settings, list):
            errs.append(f"{clabel}.requiredSettings 必须为数组")
        else:
            if len(req_settings) > MAX_ACTIVATION_REQUIRED_SETTINGS:
                errs.append(
                    f"{clabel}.requiredSettings 数量 {len(req_settings)} 超过上限 {MAX_ACTIVATION_REQUIRED_SETTINGS}"
                )
            for sidx, skey in enumerate(req_settings):
                if not isinstance(skey, str) or not skey:
                    errs.append(f"{clabel}.requiredSettings[{sidx}] {skey!r} 必须为非空字符串")
                elif len(skey.encode("utf-8")) > MAX_ACTIVATION_WORKSPACE_FILE_BYTES:
                    errs.append(
                        f"{clabel}.requiredSettings[{sidx}] {skey!r} 长度超过 {MAX_ACTIVATION_WORKSPACE_FILE_BYTES}"
                    )
                elif not ACTIVATION_SETTING_KEY_RE.match(skey):
                    errs.append(
                        f"{clabel}.requiredSettings[{sidx}] {skey!r} 非法（仅允许 [A-Za-z0-9_.:-] 与 '{{project_id}}' 占位符）"
                    )

    req_secrets = clause.get("requiredSecrets")
    if req_secrets is not None:
        if not isinstance(req_secrets, list):
            errs.append(f"{clabel}.requiredSecrets 必须为数组")
        else:
            if len(req_secrets) > MAX_ACTIVATION_REQUIRED_SECRETS:
                errs.append(
                    f"{clabel}.requiredSecrets 数量 {len(req_secrets)} 超过上限 {MAX_ACTIVATION_REQUIRED_SECRETS}"
                )
            for kidx, skey in enumerate(req_secrets):
                if not isinstance(skey, str) or not skey:
                    errs.append(f"{clabel}.requiredSecrets[{kidx}] {skey!r} 必须为非空字符串")
                elif len(skey.encode("utf-8")) > MAX_ACTIVATION_WORKSPACE_FILE_BYTES:
                    errs.append(
                        f"{clabel}.requiredSecrets[{kidx}] {skey!r} 长度超过 {MAX_ACTIVATION_WORKSPACE_FILE_BYTES}"
                    )
                elif not ACTIVATION_SECRET_KEY_RE.match(skey):
                    errs.append(f"{clabel}.requiredSecrets[{kidx}] {skey!r} 键名格式非法")
                elif skey not in declared_secrets:
                    errs.append(
                        f"{clabel}.requiredSecrets[{kidx}] {skey!r} 未在 manifest.permissions 中声明 'secret:{skey}'"
                    )

    return errs


def _validate_right_side_activation(
    activation: Any,
    mlabel: str,
    runtime_kind: str | None,
    permissions: Any,
) -> list[str]:
    errs: list[str] = []
    alabel = f"{mlabel}: rightSide.activation"
    if not isinstance(activation, dict):
        errs.append(f"{alabel} 必须为对象")
        return errs

    extra_keys = sorted(set(activation.keys()) - ACTIVATION_ALLOWED_KEYS)
    if extra_keys:
        errs.append(f"{alabel} 包含未允许字段 {extra_keys!r}")

    declared_secrets: set[str] = set()
    if isinstance(permissions, list):
        for perm in permissions:
            if isinstance(perm, str) and perm.startswith("secret:"):
                skey = perm[len("secret:") :].strip()
                if skey:
                    declared_secrets.add(skey)

    contexts = activation.get("contexts")
    if contexts is not None:
        if not isinstance(contexts, list):
            errs.append(f"{alabel}.contexts 必须为数组")
        else:
            if len(contexts) > MAX_ACTIVATION_CONTEXTS:
                errs.append(f"{alabel}.contexts 数量 {len(contexts)} 超过上限 {MAX_ACTIVATION_CONTEXTS}")
            seen_ctx: set[str] = set()
            for cidx, ctx in enumerate(contexts):
                if not isinstance(ctx, str) or ctx not in ACTIVATION_CONTEXTS:
                    errs.append(
                        f"{alabel}.contexts[{cidx}]={ctx!r} 仅允许 {sorted(ACTIVATION_CONTEXTS)}"
                    )
                elif ctx in seen_ctx:
                    errs.append(f"{alabel}.contexts 存在重复项 {ctx!r}")
                else:
                    seen_ctx.add(ctx)

    allow_archived = activation.get("allowArchivedSession")
    if allow_archived is not None and not isinstance(allow_archived, bool):
        errs.append(f"{alabel}.allowArchivedSession 必须为布尔值")

    dynamic_check = activation.get("dynamicCheck")
    if dynamic_check is not None:
        if not isinstance(dynamic_check, bool):
            errs.append(f"{alabel}.dynamicCheck 必须为布尔值")
        elif dynamic_check is True and runtime_kind in ("assets", "mcp"):
            errs.append(f"{alabel}.dynamicCheck=true 严禁用于 runtime.kind={runtime_kind!r}")

    inactive_hint = activation.get("inactiveHint")
    if inactive_hint is not None:
        errs.extend(_validate_inactive_hint_text(inactive_hint, f"{alabel}.inactiveHint"))

    inactive_action = activation.get("inactiveAction")
    if inactive_action is not None:
        if not isinstance(inactive_action, str) or inactive_action not in ACTIVATION_INACTIVE_ACTIONS:
            errs.append(
                f"{alabel}.inactiveAction={inactive_action!r} 仅允许 {sorted(ACTIVATION_INACTIVE_ACTIONS)}"
            )

    errs.extend(_validate_activation_clause(activation, alabel, declared_secrets))

    any_of = activation.get("anyOf")
    if any_of is not None:
        if not isinstance(any_of, list):
            errs.append(f"{alabel}.anyOf 必须为数组")
        else:
            if len(any_of) > MAX_ACTIVATION_ANY_OF_CLAUSES:
                errs.append(f"{alabel}.anyOf 数量 {len(any_of)} 超过上限 {MAX_ACTIVATION_ANY_OF_CLAUSES}")
            for idx, clause in enumerate(any_of):
                clabel = f"{alabel}.anyOf[{idx}]"
                if not isinstance(clause, dict):
                    errs.append(f"{clabel} 必须为对象")
                    continue
                if "anyOf" in clause:
                    errs.append(f"{clabel} 严禁嵌套 anyOf")
                extra_clause_keys = sorted(set(clause.keys()) - ACTIVATION_CLAUSE_ALLOWED_KEYS - {"anyOf"})
                if extra_clause_keys:
                    errs.append(f"{clabel} 包含未允许字段 {extra_clause_keys!r}")
                errs.extend(_validate_activation_clause(clause, clabel, declared_secrets))

    return errs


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
    mlabel = f"{rel}/manifest.json"

    if "artifact_types" in manifest:
        errs.append(f"{mlabel}: 请使用 camelCase 字段名 'artifactTypes'，禁止使用 'artifact_types'")

    extra_top_keys = sorted(set(manifest.keys()) - ALLOWED_MANIFEST_KEYS - {"artifact_types"})
    if extra_top_keys:
        errs.append(f"{mlabel}: 包含未允许顶层字段 {extra_top_keys!r}")

    if manifest.get("schemaVersion") != 1:
        errs.append(f"{mlabel}: schemaVersion 必须为 1")

    pid = manifest.get("id", "")
    if not isinstance(pid, str) or not PLUGIN_ID_RE.match(pid):
        errs.append(f"{mlabel}: id {pid!r} 必须匹配 {PLUGIN_ID_RE.pattern}")
    elif pid != plugin_dir.name:
        errs.append(f"{mlabel}: id {pid!r} 与目录名 {plugin_dir.name!r} 不一致")

    if isinstance(pid, str) and not allow_reserved and any(pid.startswith(p) for p in RESERVED_PREFIXES):
        errs.append(f"{mlabel}: id {pid!r} 禁止使用官方保留前缀 {RESERVED_PREFIXES}")

    ver = manifest.get("version")
    if ver is not None and (not isinstance(ver, str) or not SEMVER_RE.match(ver)):
        errs.append(f"{mlabel}: version {ver!r} 必须为合法语义化版本号")

    icon = manifest.get("icon")
    if icon is not None:
        errs.extend(
            _validate_plugin_relative_target(
                plugin_dir,
                icon,
                f"{mlabel}: icon",
                expect_kind="file",
                require_exists=check_local_ui,
            )
        )

    i18n = manifest.get("i18n")
    if i18n is not None:
        if not isinstance(i18n, dict):
            errs.append(f"{mlabel}: i18n 必须为对象")
        else:
            def _validate_locale_dict(loc_label: str, loc_obj: dict[str, Any]) -> None:
                tl_titles = loc_obj.get("toolTimelineTitles")
                if tl_titles is not None:
                    if not isinstance(tl_titles, dict):
                        errs.append(f"{loc_label}.toolTimelineTitles 必须为对象（工具名到标题映射）")
                    else:
                        for tkey, tval in tl_titles.items():
                            if not isinstance(tkey, str) or not TOOL_NAME_RE.match(tkey):
                                errs.append(f"{loc_label}.toolTimelineTitles 含非法工具键 {tkey!r}")
                            if not isinstance(tval, str) or not tval.strip():
                                errs.append(
                                    f"{loc_label}.toolTimelineTitles[{tkey!r}] 必须为非空字符串"
                                )
                            elif len(tval.strip()) > MAX_TIMELINE_DEFAULT_TITLE_LEN:
                                errs.append(
                                    f"{loc_label}.toolTimelineTitles[{tkey!r}] 长度超过 {MAX_TIMELINE_DEFAULT_TITLE_LEN}"
                                )
                rs_hint = loc_obj.get("rightSideInactiveHint")
                if rs_hint is not None:
                    errs.extend(_validate_inactive_hint_text(rs_hint, f"{loc_label}.rightSideInactiveHint"))

            for k, v in i18n.items():
                if k == "defaultLocale":
                    if not isinstance(v, str) or not LOCALE_TAG_RE.match(v):
                        errs.append(f"{mlabel}: i18n.defaultLocale {v!r} 必须为合法 BCP-47 语言标签")
                elif k == "localesDir":
                    errs.extend(
                        _validate_plugin_relative_target(
                            plugin_dir,
                            v,
                            f"{mlabel}: i18n.localesDir",
                            expect_kind="dir",
                            require_exists=check_local_ui,
                        )
                    )
                elif k == "locales":
                    if not isinstance(v, dict):
                        errs.append(f"{mlabel}: i18n.locales 必须为对象")
                    else:
                        for loc_tag, loc_dict in v.items():
                            if not isinstance(loc_tag, str) or not LOCALE_TAG_RE.match(loc_tag):
                                errs.append(f"{mlabel}: i18n.locales 键 {loc_tag!r} 必须为合法 BCP-47 语言标签")
                            if not isinstance(loc_dict, dict):
                                errs.append(f"{mlabel}: i18n.locales[{loc_tag!r}] 必须为对象")
                            else:
                                _validate_locale_dict(f"{mlabel}: i18n.locales[{loc_tag!r}]", loc_dict)
                elif LOCALE_TAG_RE.match(str(k)):
                    if not isinstance(v, dict):
                        errs.append(f"{mlabel}: i18n[{k!r}] 必须为对象")
                    else:
                        _validate_locale_dict(f"{mlabel}: i18n[{k!r}]", v)
                else:
                    errs.append(f"{mlabel}: i18n 包含非法键 {k!r}")

    runtime = manifest.get("runtime")
    runtime_kind: str | None = None
    if not isinstance(runtime, dict):
        errs.append(f"{mlabel}: 缺少 runtime 对象")
    else:
        kind = runtime.get("kind")
        runtime_kind = kind if isinstance(kind, str) else None
        if kind in ("grpc", "wasm"):
            entry = runtime.get("entrypoint", "")
            if not isinstance(entry, str) or not entry.strip():
                errs.append(f"{mlabel}: runtime.kind={kind!r} 时必须声明 runtime.entrypoint")
            elif not is_safe_relative(entry):
                errs.append(f"{mlabel}: runtime.entrypoint {entry!r} 必须为安全相对路径")
            elif has_symlink_in_relative_path(plugin_dir, entry.strip()):
                errs.append(f"{mlabel}: runtime.entrypoint {entry!r} 禁止为符号链接或经由符号链接访问")
        elif kind == "mcp":
            if not isinstance(runtime.get("mcpServer"), str) or not runtime["mcpServer"].strip():
                errs.append(f"{mlabel}: runtime.kind='mcp' 时必须声明 runtime.mcpServer")
        elif kind == "assets":
            # 纯静态 Skill / 提示词资产包（可选附带内联 mcpServers），无需 entrypoint 或 mcpServer。
            pass
        elif kind == "builtin":
            if not allow_reserved:
                errs.append(f"{mlabel}: runtime.kind='builtin' 仅允许官方内置插件通道")
        else:
            errs.append(f"{mlabel}: 不支持的 runtime.kind={kind!r}")

        min_proto = runtime.get("minHostProtocol", 1)
        if isinstance(min_proto, bool) or not isinstance(min_proto, int) or min_proto < 1 or min_proto > HOST_PROTOCOL_VERSION:
            errs.append(f"{mlabel}: runtime.minHostProtocol={min_proto!r} 超出当前支持版本 {HOST_PROTOCOL_VERSION}")

    builtin_cfg = manifest.get("builtin")
    if builtin_cfg is not None:
        if not allow_reserved or runtime_kind != "builtin":
            errs.append(f"{mlabel}: builtin 字段仅允许官方内置插件（runtime.kind='builtin'）声明")
        elif not isinstance(builtin_cfg, dict):
            errs.append(f"{mlabel}: builtin 必须为对象")
        else:
            extra_builtin_keys = sorted(set(builtin_cfg.keys()) - {"stage", "defaultEnabled"})
            if extra_builtin_keys:
                errs.append(f"{mlabel}: builtin 包含未允许字段 {extra_builtin_keys!r}")
            stage_val = builtin_cfg.get("stage")
            if stage_val is not None and (not isinstance(stage_val, str) or stage_val not in ("stable", "beta")):
                errs.append(f"{mlabel}: builtin.stage {stage_val!r} 必须为 'stable' 或 'beta'")
            default_enabled_val = builtin_cfg.get("defaultEnabled")
            if default_enabled_val is not None and not isinstance(default_enabled_val, bool):
                errs.append(f"{mlabel}: builtin.defaultEnabled 必须为布尔值")

    skill_dirs = manifest.get("skillDirs")
    if skill_dirs is not None:
        if not isinstance(skill_dirs, list):
            errs.append(f"{mlabel}: skillDirs 必须为数组")
        else:
            for idx, sdir in enumerate(skill_dirs):
                errs.extend(
                    _validate_plugin_relative_target(
                        plugin_dir,
                        sdir,
                        f"{mlabel}: skillDirs[{idx}]",
                        expect_kind="dir",
                        require_exists=check_local_ui,
                    )
                )

    mcp_servers = manifest.get("mcpServers")
    if mcp_servers is not None:
        if not isinstance(mcp_servers, list):
            errs.append(f"{mlabel}: mcpServers 必须为数组")
        else:
            seen_mcp_ids: set[str] = set()
            for idx, srv in enumerate(mcp_servers):
                if not isinstance(srv, dict):
                    errs.append(f"{mlabel}: mcpServers[{idx}] 必须为对象")
                    continue
                extra_mcp_keys = sorted(set(srv.keys()) - MCP_SERVER_ALLOWED_KEYS)
                if extra_mcp_keys:
                    errs.append(f"{mlabel}: mcpServers[{idx}] 包含未允许字段 {extra_mcp_keys!r}")
                srv_id = srv.get("id")
                if not isinstance(srv_id, str) or not srv_id.strip() or "__" in srv_id or not MCP_ID_RE.match(srv_id):
                    errs.append(f"{mlabel}: mcpServers[{idx}].id {srv_id!r} 非法（必须非空且禁止包含 '__'）")
                else:
                    if srv_id in seen_mcp_ids:
                        errs.append(f"{mlabel}: mcpServers 存在重复的 id {srv_id!r}")
                    seen_mcp_ids.add(srv_id)

                transport = srv.get("transport")
                if transport == "stdio":
                    cmd = srv.get("command")
                    if not isinstance(cmd, str) or not cmd.strip() or "\x00" in cmd:
                        errs.append(f"{mlabel}: mcpServers[{idx}] (stdio) 必须声明合法非空 command")
                    elif ("/" in cmd or "\\" in cmd) and not os.path.isabs(cmd.strip()):
                        errs.extend(
                            _validate_plugin_relative_target(
                                plugin_dir,
                                cmd.strip(),
                                f"{mlabel}: mcpServers[{idx}].command",
                                expect_kind="file",
                                require_exists=False,
                            )
                        )
                elif transport in ("http", "sse"):
                    srv_url = srv.get("url")
                    if not isinstance(srv_url, str) or not srv_url.strip() or is_private_or_loopback_host(srv_url):
                        errs.append(f"{mlabel}: mcpServers[{idx}].url {srv_url!r} 必须为公网 HTTPS 地址（禁止回环或私网）")
                else:
                    errs.append(f"{mlabel}: mcpServers[{idx}].transport {transport!r} 仅允许 stdio、http 或 sse")

                cwd = srv.get("cwd")
                if cwd is not None:
                    if not isinstance(cwd, str) or "\x00" in cwd or "\\" in cwd:
                        errs.append(f"{mlabel}: mcpServers[{idx}].cwd {cwd!r} 非法")
                    elif cwd.strip():
                        cwd_trimmed = cwd.strip()
                        if len(cwd_trimmed) >= 2 and cwd_trimmed[1] == ":" and cwd_trimmed[0].isalpha():
                            errs.append(f"{mlabel}: mcpServers[{idx}].cwd {cwd!r} 禁止硬编码盘符绝对路径")
                        elif os.path.isabs(cwd_trimmed):
                            p_abs = Path(cwd_trimmed)
                            if ".." in p_abs.parts or p_abs.is_symlink():
                                errs.append(f"{mlabel}: mcpServers[{idx}].cwd {cwd!r} 禁止包含 '..' 或符号链接")
                        else:
                            errs.extend(
                                _validate_plugin_relative_target(
                                    plugin_dir,
                                    cwd_trimmed,
                                    f"{mlabel}: mcpServers[{idx}].cwd",
                                    expect_kind="dir",
                                    require_exists=check_local_ui,
                                    allow_dot=True,
                                )
                            )

                args_list = srv.get("args")
                if args_list is not None and (not isinstance(args_list, list) or any(not isinstance(a, str) for a in args_list)):
                    errs.append(f"{mlabel}: mcpServers[{idx}].args 必须为字符串数组")

                for map_key in ("headers", "env", "toolApprovalOverrides"):
                    mval = srv.get(map_key)
                    if mval is not None and (
                        not isinstance(mval, dict)
                        or any(not isinstance(mk, str) or not isinstance(mv, str) for mk, mv in mval.items())
                    ):
                        errs.append(f"{mlabel}: mcpServers[{idx}].{map_key} 必须为字符串字典")

                for to_key in ("startupTimeoutSec", "toolTimeoutSec"):
                    toval = srv.get(to_key)
                    if toval is not None and (isinstance(toval, bool) or not isinstance(toval, int) or toval < 1):
                        errs.append(f"{mlabel}: mcpServers[{idx}].{to_key} 必须为正整数")

    forbid_reason = f"runtime.kind={runtime_kind!r}" if runtime_kind in ("mcp", "assets") else None
    provides_list, uses_list, ab_errs = validate_abilities_dict(
        manifest.get("abilities"),
        mlabel,
        required=True,
        forbid_artifact_reason=forbid_reason,
    )
    errs.extend(ab_errs)

    if runtime_kind == "mcp" and "ui.window@v1" in provides_list:
        errs.append(f"{mlabel}: runtime.kind='mcp' 严禁声明 ui.window@v1")
    if runtime_kind in ("mcp", "assets") and "host.window@v1" in uses_list:
        errs.append(f"{mlabel}: runtime.kind={runtime_kind!r} 严禁声明 host.window@v1")

    artifact_types = manifest.get("artifactTypes")
    if "artifact.type@v1" in provides_list:
        if not isinstance(artifact_types, list) or len(artifact_types) == 0:
            errs.append(f"{mlabel}: 声明 artifact.type@v1 时必须包含至少一个合法的 artifactTypes 项")

    if artifact_types is not None:
        if not isinstance(artifact_types, list):
            errs.append(f"{mlabel}: artifactTypes 必须为数组")
        else:
            seen_type_names: set[str] = set()
            for idx, item in enumerate(artifact_types):
                if not isinstance(item, dict):
                    errs.append(f"{mlabel}: artifactTypes[{idx}] 必须为对象")
                    continue
                extra_keys = sorted(set(item.keys()) - ARTIFACT_TYPE_ALLOWED_KEYS)
                if extra_keys:
                    errs.append(
                        f"{mlabel}: artifactTypes[{idx}] 包含未允许字段 {extra_keys!r}（须严格使用 camelCase 契约字段）"
                    )

                tname = item.get("typeName")
                if not isinstance(tname, str) or not ARTIFACT_TYPE_NAME_RE.match(tname):
                    errs.append(
                        f"{mlabel}: artifactTypes[{idx}].typeName {tname!r} 必须匹配 {ARTIFACT_TYPE_NAME_RE.pattern}"
                    )
                    if isinstance(tname, str) and tname.strip():
                        tname_norm = tname.strip().lower()
                        if tname_norm in seen_type_names:
                            errs.append(f"{mlabel}: artifactTypes 存在重复的 typeName {tname_norm!r}")
                        seen_type_names.add(tname_norm)
                else:
                    if is_reserved_artifact_type_name(tname):
                        errs.append(
                            f"{mlabel}: artifactTypes[{idx}].typeName {tname!r} 禁止覆盖内置 document/web 或使用官方保留前缀 {RESERVED_PREFIXES}"
                        )
                    tname_norm = tname.strip().lower()
                    if tname_norm in seen_type_names:
                        errs.append(f"{mlabel}: artifactTypes 存在重复的 typeName {tname_norm!r}")
                    seen_type_names.add(tname_norm)

                dname = item.get("displayName")
                if dname is not None and (not isinstance(dname, str) or not dname.strip()):
                    errs.append(f"{mlabel}: artifactTypes[{idx}].displayName 必须为非空字符串")

                desc = item.get("description")
                if desc is not None and not isinstance(desc, str):
                    errs.append(f"{mlabel}: artifactTypes[{idx}].description 必须为字符串")

                fmt_ver = item.get("formatVersion")
                if fmt_ver is not None and (isinstance(fmt_ver, bool) or not isinstance(fmt_ver, int) or fmt_ver < 1):
                    errs.append(f"{mlabel}: artifactTypes[{idx}].formatVersion {fmt_ver!r} 必须为正整数")

                entry_file = item.get("entryFile")
                if entry_file is not None:
                    if not isinstance(entry_file, str) or not is_safe_relative(entry_file):
                        errs.append(
                            f"{mlabel}: artifactTypes[{idx}].entryFile {entry_file!r} 必须为无路径穿越的安全相对路径"
                        )
                    else:
                        normalized_entry = entry_file.strip().removeprefix("./").lower()
                        if normalized_entry.startswith("_verdor"):
                            errs.append(
                                f"{mlabel}: artifactTypes[{idx}].entryFile {entry_file!r} 禁止使用保留前缀 '_verdor'"
                            )

                guidance = item.get("guidance")
                if guidance is not None and not isinstance(guidance, str):
                    errs.append(f"{mlabel}: artifactTypes[{idx}].guidance 必须为字符串")

                viewer = item.get("viewer")
                if viewer is not None:
                    if not isinstance(viewer, dict):
                        errs.append(f"{mlabel}: artifactTypes[{idx}].viewer 必须为对象")
                    else:
                        extra_viewer_keys = sorted(set(viewer.keys()) - {"kind"})
                        if extra_viewer_keys:
                            errs.append(
                                f"{mlabel}: artifactTypes[{idx}].viewer 包含未允许字段 {extra_viewer_keys!r}"
                            )
                        vkind = viewer.get("kind")
                        if vkind is not None and vkind not in ARTIFACT_VIEWER_KINDS:
                            errs.append(
                                f"{mlabel}: artifactTypes[{idx}].viewer.kind={vkind!r} 仅允许 {sorted(ARTIFACT_VIEWER_KINDS)}"
                            )

                refs = item.get("references")
                if refs is not None:
                    if not isinstance(refs, list):
                        errs.append(f"{mlabel}: artifactTypes[{idx}].references 必须为数组")
                    else:
                        seen_refs: set[str] = set()
                        for ridx, ref in enumerate(refs):
                            if not isinstance(ref, dict):
                                errs.append(f"{mlabel}: artifactTypes[{idx}].references[{ridx}] 必须为对象")
                                continue
                            extra_ref_keys = sorted(set(ref.keys()) - ARTIFACT_REF_ALLOWED_KEYS)
                            if extra_ref_keys:
                                errs.append(
                                    f"{mlabel}: artifactTypes[{idx}].references[{ridx}] 包含未允许字段 {extra_ref_keys!r}"
                                )
                            rname = ref.get("name")
                            if not isinstance(rname, str) or not rname.strip():
                                errs.append(
                                    f"{mlabel}: artifactTypes[{idx}].references[{ridx}].name 必须为非空字符串"
                                )
                            else:
                                if rname in seen_refs:
                                    errs.append(
                                        f"{mlabel}: artifactTypes[{idx}].references 存在重复的 name {rname!r}"
                                    )
                                seen_refs.add(rname)
                            rtitle = ref.get("title")
                            if rtitle is not None and (not isinstance(rtitle, str) or not rtitle.strip()):
                                errs.append(
                                    f"{mlabel}: artifactTypes[{idx}].references[{ridx}].title 必须为非空字符串"
                                )
                            rcontent = ref.get("content")
                            if rcontent is not None and not isinstance(rcontent, str):
                                errs.append(
                                    f"{mlabel}: artifactTypes[{idx}].references[{ridx}].content 必须为字符串"
                                )
                            rpath = ref.get("path")
                            if rpath is not None:
                                if not isinstance(rpath, str) or not is_safe_relative(rpath):
                                    errs.append(
                                        f"{mlabel}: artifactTypes[{idx}].references[{ridx}].path {rpath!r} 必须为无路径穿越的安全相对路径"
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
                                            f"{mlabel}: artifactTypes[{idx}].references[{ridx}].path {rpath!r} 逃逸插件目录"
                                        )
                                    if is_symlink:
                                        errs.append(
                                            f"{mlabel}: artifactTypes[{idx}].references[{ridx}].path {rpath!r} 禁止为符号链接或经由符号链接访问"
                                        )
                                    elif not escaped:
                                        try:
                                            st = ref_raw.lstat()
                                        except FileNotFoundError:
                                            errs.append(
                                                f"{mlabel}: artifactTypes[{idx}].references[{ridx}].path 指向的参考文件缺失 {rpath!r}"
                                            )
                                        except OSError as exc:
                                            errs.append(
                                                f"{mlabel}: artifactTypes[{idx}].references[{ridx}].path 无法访问参考文件 {rpath!r}: {exc}"
                                            )
                                        else:
                                            if not stat.S_ISREG(st.st_mode):
                                                errs.append(
                                                    f"{mlabel}: artifactTypes[{idx}].references[{ridx}].path 指向的路径必须为常规文件 {rpath!r}"
                                                )

    errs.extend(validate_permission_list(manifest.get("permissions", []), mlabel))

    links = manifest.get("links")
    if links is not None:
        if not isinstance(links, list):
            errs.append(f"{mlabel}: links 必须为数组")
        else:
            for lidx, lr in enumerate(links):
                if not isinstance(lr, dict):
                    errs.append(f"{mlabel}: links[{lidx}] 必须为对象")
                    continue
                ovt = lr.get("openViewIdTemplate")
                if ovt is not None:
                    if not isinstance(ovt, str):
                        errs.append(f"{mlabel}: links[{lidx}].openViewIdTemplate 必须为字符串")
                    elif len(ovt.encode("utf-8")) > MAX_OPTIMISTIC_TEMPLATE_BYTES:
                        errs.append(
                            f"{mlabel}: links[{lidx}].openViewIdTemplate 超过 {MAX_OPTIMISTIC_TEMPLATE_BYTES} 字节上限"
                        )
                osheet = lr.get("openSheet")
                if osheet is not None and not isinstance(osheet, bool):
                    errs.append(f"{mlabel}: links[{lidx}].openSheet 必须为布尔值")

    right_side = manifest.get("rightSide")
    if right_side is not None:
        if not isinstance(right_side, dict):
            errs.append(f"{mlabel}: rightSide 必须为对象")
        else:
            ui_mode = right_side.get("uiMode")
            if ui_mode is not None and ui_mode not in ("declarative", "html"):
                errs.append(f"{mlabel}: 非法 rightSide.uiMode={ui_mode!r}")
            chrome_mode = right_side.get("chromeMode")
            if chrome_mode is not None and chrome_mode not in ("default", "edge"):
                errs.append(f"{mlabel}: 非法 rightSide.chromeMode={chrome_mode!r}（仅允许 default 或 edge）")
            keep_alive = right_side.get("keepAlive")
            if keep_alive is not None and not isinstance(keep_alive, bool):
                errs.append(f"{mlabel}: rightSide.keepAlive 必须为布尔值")
            views = right_side.get("views")
            if views is not None:
                if not isinstance(views, list):
                    errs.append(f"{mlabel}: rightSide.views 必须为数组")
                elif len(views) > MAX_REGISTERED_VIEWS:
                    errs.append(f"{mlabel}: rightSide.views 数量 {len(views)} 超过上限 {MAX_REGISTERED_VIEWS}")
                else:
                    for vidx, view in enumerate(views):
                        if not isinstance(view, dict):
                            errs.append(f"{mlabel}: rightSide.views[{vidx}] 必须为对象")
                            continue
                        vid = view.get("viewId")
                        if not isinstance(vid, str) or not vid.strip():
                            errs.append(f"{mlabel}: rightSide.views[{vidx}].viewId 必须为非空字符串")
                        vslot = view.get("slot")
                        if vslot is not None and vslot not in ("compact", "sheet"):
                            errs.append(f"{mlabel}: rightSide.views[{vidx}].slot={vslot!r} 仅允许 compact 或 sheet")
                        for tkey in ("optimisticTitleTemplate", "optimisticSubtitleTemplate"):
                            tval = view.get(tkey)
                            if tval is not None:
                                if not isinstance(tval, str):
                                    errs.append(f"{mlabel}: rightSide.views[{vidx}].{tkey} 必须为字符串")
                                elif len(tval.encode("utf-8")) > MAX_OPTIMISTIC_TEMPLATE_BYTES:
                                    errs.append(
                                        f"{mlabel}: rightSide.views[{vidx}].{tkey} 超过 {MAX_OPTIMISTIC_TEMPLATE_BYTES} 字节上限"
                                    )

            if ui_mode == "html" or "entry" in right_side:
                entry_rel = right_side.get("entry")
                if entry_rel is None and ui_mode == "html":
                    entry_rel = "./ui/index.html"
                errs.extend(
                    _validate_plugin_relative_target(
                        plugin_dir,
                        entry_rel,
                        f"{mlabel}: rightSide.entry",
                        expect_kind="file",
                        require_exists=check_local_ui,
                    )
                )

            sheet = right_side.get("sheet")
            if isinstance(sheet, dict):
                policy = sheet.get("policy")
                if policy is not None and policy not in ("locked-compact", "sheet-on-select", "sheet-on-open"):
                    errs.append(f"{mlabel}: 非法 rightSide.sheet.policy={policy!r}")
                ratio = sheet.get("defaultWidthRatio")
                if ratio is not None:
                    if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or ratio < MIN_SHEET_RATIO or ratio > MAX_SHEET_RATIO:
                        errs.append(
                            f"{mlabel}: rightSide.sheet.defaultWidthRatio={ratio!r} 必须位于 [{MIN_SHEET_RATIO}, {MAX_SHEET_RATIO}]"
                        )

            activation = right_side.get("activation")
            if activation is not None:
                errs.extend(
                    _validate_right_side_activation(
                        activation,
                        mlabel,
                        runtime_kind,
                        manifest.get("permissions", []),
                    )
                )

    windows = manifest.get("windows")
    if "ui.window@v1" in provides_list:
        if not isinstance(windows, list) or len(windows) == 0:
            errs.append(f"{mlabel}: 声明 ui.window@v1 时必须包含至少一个合法的 windows 蓝图项")
    if windows is not None:
        if not isinstance(windows, list):
            errs.append(f"{mlabel}: windows 必须为数组")
        elif len(windows) > MAX_WINDOW_BLUEPRINTS:
            errs.append(f"{mlabel}: windows 数量 {len(windows)} 超过上限 {MAX_WINDOW_BLUEPRINTS}")
        else:
            seen_wkeys: set[str] = set()
            auto_open_count = 0
            for widx, win in enumerate(windows):
                if not isinstance(win, dict):
                    errs.append(f"{mlabel}: windows[{widx}] 必须为对象")
                    continue
                extra_wkeys = sorted(set(win.keys()) - WINDOW_BLUEPRINT_ALLOWED_KEYS)
                if extra_wkeys:
                    errs.append(f"{mlabel}: windows[{widx}] 包含未允许字段 {extra_wkeys!r}")
                wkey = win.get("windowKey")
                if not isinstance(wkey, str) or not WINDOW_KEY_RE.match(wkey):
                    errs.append(f"{mlabel}: windows[{widx}].windowKey {wkey!r} 必须匹配 {WINDOW_KEY_RE.pattern}")
                elif wkey in seen_wkeys:
                    errs.append(f"{mlabel}: windows 存在重复的 windowKey {wkey!r}")
                else:
                    seen_wkeys.add(wkey)
                preset = win.get("preset")
                if preset not in ("panel", "overlay"):
                    errs.append(f"{mlabel}: windows[{widx}].preset={preset!r} 仅允许 panel 或 overlay")
                if win.get("autoOpenOnEnable") is True:
                    auto_open_count += 1
                wmode = win.get("uiMode") or "declarative"
                if wmode not in ("declarative", "html"):
                    errs.append(f"{mlabel}: windows[{widx}].uiMode={wmode!r} 仅允许 declarative 或 html")
                if wmode == "html" and "ui.iframe@v1" not in provides_list:
                    errs.append(f"{mlabel}: windows[{widx}] 声明 uiMode='html' 时必须同时提供 ui.iframe@v1")
                if wmode == "declarative" and runtime_kind != "assets" and "ui.sdui@v1" not in provides_list:
                    errs.append(f"{mlabel}: windows[{widx}] 声明 uiMode='declarative' 时必须同时提供 ui.sdui@v1")
                if preset == "overlay":
                    for dim_key in ("defaultWidth", "defaultHeight", "minWidth", "minHeight", "maxWidth", "maxHeight"):
                        dval = win.get(dim_key)
                        if dval is not None:
                            if isinstance(dval, bool) or not isinstance(dval, int):
                                errs.append(f"{mlabel}: windows[{widx}].{dim_key} 必须为整数")
                            elif dval > 420 or (dval != 0 and dval < 48):
                                errs.append(f"{mlabel}: windows[{widx}] (overlay).{dim_key}={dval} 必须位于 [48, 420]")
                elif preset == "panel":
                    for dim_key, floor_px in (("minWidth", 280), ("minHeight", 240)):
                        dval = win.get(dim_key)
                        if dval is not None and (isinstance(dval, bool) or not isinstance(dval, int) or dval < floor_px):
                            errs.append(f"{mlabel}: windows[{widx}] (panel).{dim_key}={dval!r} 不得小于 {floor_px}")
                cmode = win.get("chromeMode")
                if cmode is not None and cmode not in ("standard", "frameless"):
                    errs.append(f"{mlabel}: windows[{widx}].chromeMode={cmode!r} 仅允许 standard 或 frameless")
                ct = win.get("clickThrough")
                if ct is not None and ct not in ("none", "regions", "dynamic_hit_test"):
                    errs.append(f"{mlabel}: windows[{widx}].clickThrough={ct!r} 非法")
                for rel_key in ("entry", "staticViewPath"):
                    rval = win.get(rel_key)
                    if rval is not None:
                        if not isinstance(rval, str) or not is_safe_relative(rval):
                            errs.append(f"{mlabel}: windows[{widx}].{rel_key} 必须为安全相对路径")
                        elif check_local_ui:
                            errs.extend(
                                _validate_plugin_relative_target(
                                    plugin_dir,
                                    f"ui/{rval.lstrip('./')}" if not rval.lstrip("./").startswith("ui/") else rval,
                                    f"{mlabel}: windows[{widx}].{rel_key}",
                                    expect_kind="file",
                                    require_exists=True,
                                )
                            )
                pop = win.get("popover")
                if pop is not None:
                    if not isinstance(pop, dict):
                        errs.append(f"{mlabel}: windows[{widx}].popover 必须为对象")
                    else:
                        extra_pk = sorted(set(pop.keys()) - WINDOW_POPOVER_ALLOWED_KEYS)
                        if extra_pk:
                            errs.append(f"{mlabel}: windows[{widx}].popover 包含未允许字段 {extra_pk!r}")
                for plat in ("mobile", "web", "tui"):
                    pcfg = win.get(plat)
                    if pcfg is not None:
                        if not isinstance(pcfg, dict):
                            errs.append(f"{mlabel}: windows[{widx}].{plat} 必须为对象")
                        else:
                            extra_pl = sorted(set(pcfg.keys()) - WINDOW_PLATFORM_ALLOWED_KEYS)
                            if extra_pl:
                                errs.append(f"{mlabel}: windows[{widx}].{plat} 包含未允许字段 {extra_pl!r}")
                            pmode = pcfg.get("mode")
                            if pmode is not None and pmode not in ("declarative", "in_workbench", "badge", "hidden"):
                                errs.append(f"{mlabel}: windows[{widx}].{plat}.mode={pmode!r} 非法")
            if auto_open_count > 1:
                errs.append(f"{mlabel}: 单插件 windows[] 至多允许 1 个 autoOpenOnEnable=true")

    tools = manifest.get("tools", [])
    if tools is not None:
        if not isinstance(tools, list):
            errs.append(f"{mlabel}: tools 必须为数组")
        else:
            for idx, tool in enumerate(tools):
                if not isinstance(tool, dict):
                    errs.append(f"{mlabel}: tools[{idx}] 元素必须为对象")
                    continue
                extra_tkeys = sorted(set(tool.keys()) - TOOL_ALLOWED_KEYS)
                if extra_tkeys:
                    errs.append(f"{mlabel}: tools[{idx}] 包含未允许字段 {extra_tkeys!r}")
                tname = tool.get("name", "")
                if not isinstance(tname, str) or not TOOL_NAME_RE.match(tname):
                    errs.append(f"{mlabel}: 非法 tool.name={tname!r}")
                if not isinstance(tool.get("description"), str) or not tool["description"].strip():
                    errs.append(f"{mlabel}: tool {tname!r} 缺少 description")
                req_appr = tool.get("requiresApproval")
                if req_appr is not None and not isinstance(req_appr, bool):
                    errs.append(f"{mlabel}: tool {tname!r} requiresApproval 必须为布尔值")
                in_schema = tool.get("inputSchema")
                if in_schema is not None and not isinstance(in_schema, dict):
                    errs.append(f"{mlabel}: tool {tname!r} inputSchema 必须为对象")
                tl_title = tool.get("timelineDefaultTitle")
                if tl_title is not None:
                    if not isinstance(tl_title, str) or not tl_title.strip():
                        errs.append(f"{mlabel}: tool {tname!r} timelineDefaultTitle 必须为非空字符串")
                    elif len(tl_title.strip()) > MAX_TIMELINE_DEFAULT_TITLE_LEN:
                        errs.append(
                            f"{mlabel}: tool {tname!r} timelineDefaultTitle 长度超过 {MAX_TIMELINE_DEFAULT_TITLE_LEN}"
                        )
                tl_icon = tool.get("timelineIcon")
                if tl_icon is not None:
                    if not isinstance(tl_icon, str) or tl_icon not in TIMELINE_ICON_ALLOWLIST:
                        errs.append(f"{mlabel}: tool {tname!r} timelineIcon={tl_icon!r} 不在允许白名单内")
                max_timeout = tool.get("maxTimeoutSec")
                if max_timeout is not None:
                    if isinstance(max_timeout, bool) or not isinstance(max_timeout, int) or max_timeout < 1 or max_timeout > 1800:
                        errs.append(f"{mlabel}: tool {tname!r} maxTimeoutSec={max_timeout!r} 必须为 1..1800 的整数")

    slash_commands = manifest.get("slashCommands")
    if slash_commands is not None:
        if not isinstance(slash_commands, list):
            errs.append(f"{mlabel}: slashCommands 必须为数组")
        else:
            seen_cmds: set[str] = set()
            for idx, cmd in enumerate(slash_commands):
                if not isinstance(cmd, dict):
                    errs.append(f"{mlabel}: slashCommands[{idx}] 必须为对象")
                    continue
                extra_cmd_keys = sorted(set(cmd.keys()) - SLASH_COMMAND_ALLOWED_KEYS)
                if extra_cmd_keys:
                    errs.append(f"{mlabel}: slashCommands[{idx}] 包含未允许字段 {extra_cmd_keys!r}")
                cname = cmd.get("name", "")
                if not isinstance(cname, str) or not TOOL_NAME_RE.match(cname):
                    errs.append(f"{mlabel}: 非法 slashCommands[{idx}].name={cname!r}")
                elif cname in seen_cmds:
                    errs.append(f"{mlabel}: slashCommands 存在重复命令名 {cname!r}")
                else:
                    seen_cmds.add(cname)
                cdesc = cmd.get("description")
                if not isinstance(cdesc, str) or not cdesc.strip():
                    errs.append(f"{mlabel}: slashCommands[{idx}] ({cname!r}) 缺少 description")
                chint = cmd.get("argumentHint")
                if chint is not None and not isinstance(chint, str):
                    errs.append(f"{mlabel}: slashCommands[{idx}].argumentHint 必须为字符串")

    settings = manifest.get("settings")
    if settings is not None:
        if isinstance(settings, list):
            seen_skeys: set[str] = set()
            for idx, sitem in enumerate(settings):
                if not isinstance(sitem, dict):
                    errs.append(f"{mlabel}: settings[{idx}] 必须为对象")
                    continue
                extra_skeys = sorted(set(sitem.keys()) - SETTING_ITEM_ALLOWED_KEYS)
                if extra_skeys:
                    errs.append(f"{mlabel}: settings[{idx}] 包含未允许字段 {extra_skeys!r}")
                skey = sitem.get("key", "")
                if not isinstance(skey, str) or not SETTING_KEY_RE.match(skey):
                    errs.append(f"{mlabel}: settings[{idx}].key {skey!r} 非法")
                elif skey in seen_skeys:
                    errs.append(f"{mlabel}: settings 存在重复 key {skey!r}")
                else:
                    seen_skeys.add(skey)
                stype = sitem.get("type")
                if stype is not None and stype not in SETTING_VALUE_TYPES:
                    errs.append(f"{mlabel}: settings[{idx}].type={stype!r} 非法")
                for bfield in ("required", "secret"):
                    bval = sitem.get(bfield)
                    if bval is not None and not isinstance(bval, bool):
                        errs.append(f"{mlabel}: settings[{idx}].{bfield} 必须为布尔值")
        elif isinstance(settings, dict):
            for skey in settings.keys():
                if not isinstance(skey, str) or not SETTING_KEY_RE.match(skey):
                    errs.append(f"{mlabel}: settings 键 {skey!r} 非法")
        else:
            errs.append(f"{mlabel}: settings 必须为数组或对象")

    return errs


def validate_listing(
    plugin_dir: Path,
    listing: dict[str, Any],
    manifest: dict[str, Any],
    expected_channel: str,
    valid_categories: set[str],
    root: Path | None = None,
    manifest_sha256: str = "",
) -> list[str]:
    base = root if root is not None else ROOT
    errs: list[str] = []
    rel = _rel_label(plugin_dir, base)
    llabel = f"{rel}/listing.json"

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
            errs.append(f"{llabel}: 缺少必填字段 {field!r}")

    if listing.get("schemaVersion") != 1:
        errs.append(f"{llabel}: schemaVersion 必须为 1")

    pid = listing.get("id")
    if pid != plugin_dir.name or pid != manifest.get("id"):
        errs.append(f"{llabel}: id {pid!r} 必须与目录名及 manifest.json 一致")

    channel = listing.get("channel")
    if channel != expected_channel:
        errs.append(f"{llabel}: channel 应为 {expected_channel!r}，实际为 {channel!r}")

    cats = listing.get("categories")
    if not isinstance(cats, list) or not cats:
        errs.append(f"{llabel}: categories 必须为非空数组")
    else:
        for c in cats:
            if c not in valid_categories:
                errs.append(f"{llabel}: 未知分类 {c!r}")

    platforms = listing.get("platforms")
    if platforms is not None:
        if not isinstance(platforms, list) or any(p not in VALID_PLATFORMS for p in platforms):
            errs.append(f"{llabel}: platforms 包含非法值 {platforms!r}")

    repo = listing.get("repository", "")
    if not isinstance(repo, str) or not repo.startswith("https://"):
        errs.append(f"{llabel}: repository 必须为 https:// 链接")

    if listing.get("manifestPath") != "./manifest.json":
        errs.append(f"{llabel}: manifestPath 必须固定为 './manifest.json'")

    source = listing.get("source")
    if not isinstance(source, dict):
        errs.append(f"{llabel}: source 必须为对象")
    else:
        stype = source.get("type")
        if expected_channel == "builtin":
            if stype != "builtin" or listing.get("installable") is not False:
                errs.append(f"{llabel}: builtin 通道必须设置 source.type='builtin' 且 installable=false")
        elif expected_channel == "official":
            if stype not in ("monorepo", "external"):
                errs.append(f"{llabel}: official 通道 source.type 必须为 monorepo 或 external")
        elif expected_channel == "community":
            if stype not in ("external", "monorepo"):
                errs.append(f"{llabel}: community 通道 source.type 必须为 external 或 monorepo")

        release_url = source.get("releaseUrl")
        if release_url is not None:
            if not isinstance(release_url, str) or not release_url.startswith("https://") or has_duplicate_releases_segment(release_url):
                errs.append(f"{llabel}: source.releaseUrl {release_url!r} 非法（须为 https:// 且禁止包含 '/releases/releases/'）")

        src_artifacts = source.get("artifacts")
        if src_artifacts is not None:
            if not isinstance(src_artifacts, dict):
                errs.append(f"{llabel}: source.artifacts 必须为对象")
            else:
                seen_native_shas: set[str] = set()
                for plat, art in src_artifacts.items():
                    if plat not in VALID_PLATFORMS:
                        errs.append(f"{llabel}: source.artifacts 平台键 {plat!r} 非法")
                    if not isinstance(art, dict):
                        errs.append(f"{llabel}: source.artifacts[{plat!r}] 必须为对象")
                        continue
                    aurl = art.get("url", "")
                    asha = str(art.get("sha256") or "").strip().lower()
                    if not isinstance(aurl, str) or not aurl.startswith("https://") or is_private_or_loopback_host(aurl):
                        errs.append(f"{llabel}: source.artifacts[{plat!r}].url {aurl!r} 必须为公网 https:// 地址")
                    elif has_duplicate_releases_segment(aurl):
                        errs.append(f"{llabel}: source.artifacts[{plat!r}].url {aurl!r} 包含非法重复路径段 '/releases/releases/'")
                    if not SHA256_RE.match(asha):
                        errs.append(f"{llabel}: source.artifacts[{plat!r}].sha256 {asha!r} 必须为 64 位小写 hex")
                    elif manifest_sha256 and asha == manifest_sha256.lower():
                        errs.append(f"{llabel}: source.artifacts[{plat!r}].sha256 严禁直接复用 manifestSha256")
                    elif plat != "any":
                        if asha in seen_native_shas:
                            errs.append(f"{llabel}: source.artifacts 不同原生平台禁止复用相同压缩包 sha256 {asha!r}")
                        seen_native_shas.add(asha)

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

        manifest_raw = (plugin_dir / "manifest.json").read_bytes()
        manifest_sha256 = hashlib.sha256(manifest_raw).hexdigest()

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
        errors.extend(
            validate_listing(
                plugin_dir,
                listing,
                manifest,
                expected_channel,
                valid_categories,
                root=base,
                manifest_sha256=manifest_sha256,
            )
        )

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
