#!/usr/bin/env python3
"""VerdorPlugins 双区市场校验器、4 类安全 PR 门禁与 verdor-market.v1 快照构建器（零外部依赖）。

对应设计：VerdorDocument/engineering/design/0037-product-verdor-plugins-marketplace-design.md
线协议对齐：VerdorDaemon/internal/plugin/market/types.go (SnapshotWire / ListingWire)
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent

MARKET_LISTING_ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}/[a-z][a-z0-9-]{1,47}$")
SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$")
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
MCP_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
ABILITY_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*@v[1-9][0-9]*$")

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
    "ui.window@v1",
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
    "host.window@v1",
}

ALLOWED_ARTIFACT_PERMISSIONS = {
    "artifact:read",
    "artifact:write",
    "artifact:comment",
    "window:manage",
    "window:pointer_vector",
    "window:wasm_eval",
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
    "window:manage",
    "window:pointer_vector",
    "window:wasm_eval",
}

NETWORK_PERM_RE = re.compile(r"^network:[a-zA-Z0-9.-]+(:[0-9]+)?$")
NETWORK_WILDCARD_PERM_RE = re.compile(
    r"^network:\*\.(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$"
)
SECRET_PERM_RE = re.compile(r"^secret:[a-zA-Z0-9_.-]+$")
MCP_PERM_RE = re.compile(r"^mcp:(?:stdio|remote):([A-Za-z0-9][A-Za-z0-9_.-]{0,63})$")

VALID_SECTIONS = {"plugins", "mcp_skills"}
VALID_KINDS = {"wasm_plugin", "grpc_plugin", "bundle_plugin", "mcp_server", "skill"}
VALID_BADGES = {"official", "verified", "upstream", "community"}
VALID_STATUSES = {"live", "unlisted", "yanked"}
VALID_TARGETS = {
    "any",
    "darwin-arm64",
    "darwin-amd64",
    "linux-amd64",
    "linux-arm64",
    "windows-amd64",
    "windows-arm64",
}
VALID_FORMATS = {
    "vpkg_zip",
    "mcpb",
    "skill_zip",
    "remote_mcp",
    "npm_pkg",
    "pypi_pkg",
    "oci_pkg",
}

MAX_OVERVIEW_BYTES = 32 * 1024  # 32 KiB
MAX_SKILL_BUNDLE_BYTES = 5 * 1024 * 1024  # 5 MiB

# 规则 1：OVERVIEW.md 反垃圾规则（design/0037 §二.5）
BADGE_IMAGE_RE = re.compile(
    r"!\[[^\]]*\]\(\s*https?://(?:img\.shields\.io|shields\.io|badgen\.net|badge\.fury\.io|codecov\.io)[^)]*\)",
    re.IGNORECASE,
)
INSTALL_CMD_BLOCK_RE = re.compile(
    r"```[^\n]*\n[\s\S]*?\b(?:npm\s+install|npm\s+i\b|pnpm\s+add|yarn\s+add|pip\s+install|verdor(?:-cli)?\s+market\s+install|git\s+clone|curl\s+[^\n]*\|\s*(?:ba)?sh)\b[\s\S]*?```",
    re.IGNORECASE,
)
FORBIDDEN_OVERVIEW_HEADING_RE = re.compile(
    r"^\s{0,3}#{1,6}\s+(?:changelog|contributing|license|installation|install)\b",
    re.IGNORECASE | re.MULTILINE,
)

# 规则 2：硬编码密钥与凭据特征扫描
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("GitHub Token", re.compile(r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("OpenAI / Anthropic API Key", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b")),
    ("Google API Key", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Slack Token", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{16,}\b")),
    ("Private Key Block", re.compile(r"-----BEGIN\s+(?:RSA|EC|OPENSSH|ED25519|PGP)?\s*PRIVATE KEY-----")),
)

# 规则 4：SKILL.md Prompt 外泄与恶意引导特征扫描
PROMPT_EXFIL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("敏感私密路径诱导读取", re.compile(r"(?:~/\.ssh/id_|/etc/shadow|\.verdor/[^\s]*secrets\.json)", re.IGNORECASE)),
    ("管道远程执行指令", re.compile(r"\b(?:curl|wget)\b[^\n|]*\|\s*(?:sh|bash|zsh)\b", re.IGNORECASE)),
    ("反弹 Shell / 敏感外传命令", re.compile(r"(?:\bnc\s+-e\b|\bcurl\s+[^\n]*(?:-d|--data|-F)\s+[^\n]*(?:@~/\.|secrets|id_rsa|\$\{?(?:OPENAI|ANTHROPIC|GITHUB)_))", re.IGNORECASE)),
    ("提示词越狱覆盖指令", re.compile(r"\bignore\s+(?:all\s+)?previous\s+instructions\b", re.IGNORECASE)),
)


def is_valid_network_permission(perm: str) -> bool:
    """校验显式主机或受限子域通配（network:*.<domain>，至少 2 段且末段含字母），对齐 Daemon manifest.go。"""
    if NETWORK_PERM_RE.match(perm):
        return True
    if NETWORK_WILDCARD_PERM_RE.match(perm):
        tld = perm.rsplit(".", 1)[-1]
        return any(ch.isascii() and ch.isalpha() for ch in tld)
    return False


def is_valid_permission(perm: str) -> bool:
    """判断单个权限声明是否属于 VerdorDaemon 规范权限词典。"""
    if perm in FIXED_PERMISSIONS or is_valid_network_permission(perm) or SECRET_PERM_RE.match(perm):
        return True
    m = MCP_PERM_RE.match(perm)
    if m and "__" not in m.group(1):
        return True
    return False


def validate_permission_list(permissions: Any, label: str) -> list[str]:
    """统一校验 manifest.json 与精选 listing.json 的 permissions 数组。"""
    errs: list[str] = []
    if permissions is None:
        return errs
    if not isinstance(permissions, list):
        errs.append(f"{label}: permissions 必须为数组")
        return errs
    for perm in permissions:
        if not isinstance(perm, str) or not perm.strip():
            errs.append(f"{label}: permissions 含非法空项 {perm!r}")
        elif perm.strip().lower().startswith("events:") and "*" in perm:
            errs.append(f"{label}: 禁止使用事件通配符权限 {perm!r}，请声明具体事件域")
        elif perm.strip().lower().startswith("artifact:"):
            if perm not in ALLOWED_ARTIFACT_PERMISSIONS:
                errs.append(
                    f"{label}: 非法产物权限声明 {perm!r}（仅允许 artifact:read、artifact:write、artifact:comment，严禁通配符或 artifact:erase）"
                )
        elif not is_valid_permission(perm):
            errs.append(f"{label}: 未知或非法权限声明 {perm!r}（须对齐 Daemon 规范权限词典）")
    return errs


def validate_abilities_dict(
    abilities: Any,
    label: str,
    *,
    required: bool = False,
    forbid_artifact_reason: str | None = None,
) -> tuple[list[str], list[str], list[str]]:
    """统一校验 abilities.provides 与 abilities.uses 白名单及方向约束。"""
    errs: list[str] = []
    provides_list: list[str] = []
    uses_list: list[str] = []
    if abilities is None:
        if required:
            errs.append(f"{label}: 缺少 abilities 对象")
        return provides_list, uses_list, errs

    if not isinstance(abilities, dict):
        errs.append(f"{label}: abilities 必须为对象")
        return provides_list, uses_list, errs

    extra_keys = sorted(set(abilities.keys()) - {"provides", "uses"})
    if extra_keys:
        errs.append(f"{label}: abilities 包含未允许字段 {extra_keys!r}")

    provides = abilities.get("provides", [])
    uses = abilities.get("uses", [])
    if not isinstance(provides, list) or not isinstance(uses, list):
        errs.append(f"{label}: abilities.provides 与 uses 必须为数组")
        return provides_list, uses_list, errs

    for ab in provides:
        if not isinstance(ab, str) or not ABILITY_RE.match(ab):
            errs.append(f"{label}: 非法 provides ability {ab!r}")
        elif ab in USES_ABILITIES:
            errs.append(f"{label}: {ab!r} 属于 uses 能力，不能放入 provides")
        elif ab not in PROVIDES_ABILITIES:
            errs.append(f"{label}: 未知 provides ability {ab!r}")
        else:
            provides_list.append(ab)

    for ab in uses:
        if not isinstance(ab, str) or not ABILITY_RE.match(ab):
            errs.append(f"{label}: 非法 uses ability {ab!r}")
        elif ab in PROVIDES_ABILITIES:
            errs.append(f"{label}: {ab!r} 属于 provides 能力，不能放入 uses")
        elif ab not in USES_ABILITIES:
            errs.append(f"{label}: 未知 uses ability {ab!r}")
        else:
            uses_list.append(ab)

    if forbid_artifact_reason:
        if "artifact.type@v1" in provides_list:
            errs.append(f"{label}: {forbid_artifact_reason} 严禁声明 artifact.type@v1（仅允许 grpc 或 wasm 运行时）")
        if "host.artifact@v1" in uses_list:
            errs.append(f"{label}: {forbid_artifact_reason} 严禁声明 host.artifact@v1（仅允许 grpc 或 wasm 运行时）")

    return provides_list, uses_list, errs


def normalize_release_base_url(raw_url: str) -> str:
    """安全剥离 GitHub 仓库/发布页地址尾部的 /releases/download 或 /releases，防止拼接出重复路径段。"""
    u = str(raw_url or "").strip().rstrip("/")
    while True:
        lower = u.lower()
        if lower.endswith("/releases/download"):
            u = u[: -len("/releases/download")].rstrip("/")
        elif lower.endswith("/releases"):
            u = u[: -len("/releases")].rstrip("/")
        else:
            break
    return u


def build_github_release_asset_url(base_url: str, version: str, plugin_id: str, platform: str) -> str:
    """合成规范化的 GitHub Release 产物下载地址（确保绝不出现 /releases/releases/download/）。"""
    clean_base = normalize_release_base_url(base_url or "https://github.com/VerdorAI/VerdorPlugins")
    clean_ver = str(version or "0.1.0").strip().lstrip("v")
    target = str(platform or "any").strip().replace("/", "-")
    return f"{clean_base}/releases/download/v{clean_ver}/{plugin_id}-{clean_ver}-{target}.zip"


def has_duplicate_releases_segment(url: str) -> bool:
    """检测 URL 中是否出现非法的 /releases/releases/ 重复路径段。"""
    return "/releases/releases/" in str(url or "").strip().lower()


def is_private_or_loopback_host(url: str) -> bool:
    """拦截远程 MCP / 下载地址中的回环地址、内网 IP 与非 HTTPS 明文地址。"""
    parsed = urlparse(url.strip())
    if parsed.scheme != "https":
        return True
    if parsed.username or parsed.password:
        return True
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".localhost", ".internal")):
        return True
    if "." not in host and ":" not in host:
        return True
    try:
        ip = ipaddress.ip_address(host)
        return (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        )
    except ValueError:
        return False


def scan_secrets(text: str, label: str) -> list[str]:
    """扫描文本中的硬编码明文密钥/私钥特征。"""
    errs: list[str] = []
    for name, pattern in SECRET_PATTERNS:
        if pattern.search(text):
            errs.append(f"{label}: 命中硬编码凭据规则（{name}），严禁在市场条目或文档中提交明文密钥")
    return errs


def validate_overview_markdown(text: str, label: str) -> list[str]:
    """校验受控 OVERVIEW.md（禁徽章、禁安装命令块、禁冗余章节、<= 32 KiB、禁密钥）。"""
    errs: list[str] = []
    raw_bytes = text.encode("utf-8")
    if len(raw_bytes) > MAX_OVERVIEW_BYTES:
        errs.append(f"{label}: 体积 {len(raw_bytes)} B 超出 32 KiB 上限")
    if not text.strip():
        errs.append(f"{label}: 内容不能为空")
        return errs
    if BADGE_IMAGE_RE.search(text):
        errs.append(f"{label}: 禁止在 OVERVIEW.md 中嵌入外部徽章图片（shields.io / badgen.net 等）")
    if INSTALL_CMD_BLOCK_RE.search(text):
        errs.append(f"{label}: 禁止在 OVERVIEW.md 中包含安装命令代码块（安装按钮由市场 UI 统一提供）")
    if FORBIDDEN_OVERVIEW_HEADING_RE.search(text):
        errs.append(f"{label}: 禁止包含 Changelog / Contributing / License / Installation 大段落")
    errs.extend(scan_secrets(text, label))
    return errs


def validate_skill_markdown(text: str, label: str) -> list[str]:
    """校验 SKILL.md 的安全边界（Prompt 外泄模式与密钥扫描）。"""
    errs: list[str] = []
    if not text.strip():
        errs.append(f"{label}: SKILL.md 不能为空")
        return errs
    for reason, pattern in PROMPT_EXFIL_PATTERNS:
        if pattern.search(text):
            errs.append(f"{label}: 命中安全外泄拦截规则（{reason}）")
    errs.extend(scan_secrets(text, label))
    return errs


def derive_trust_tier(listing: dict[str, Any], has_scripts: bool = False) -> str:
    """严格按最高风险等级 T3 > T2 > T1 > T0 静态推导不可伪造 trustTier，杜绝远程 MCP 提前返回导致的风险降级。"""
    kind = str(listing.get("kind") or "").strip().lower()
    effective_has_scripts = bool(has_scripts or listing.get("hasScripts"))

    mcps = listing.get("mcpServers") if isinstance(listing.get("mcpServers"), list) else []
    mcp_transports = {
        str(srv.get("transport") or "").strip().lower()
        for srv in mcps
        if isinstance(srv, dict)
    }

    raw_perms = listing.get("permissions") if isinstance(listing.get("permissions"), list) else []
    perms = [str(p).strip().lower() for p in raw_perms if isinstance(p, str)]

    artifact_formats: set[str] = set()
    versions = listing.get("versions") if isinstance(listing.get("versions"), list) else []
    for ver in versions:
        if not isinstance(ver, dict):
            continue
        for art in ver.get("artifacts") or []:
            if isinstance(art, dict):
                fmt = str(art.get("format") or "").strip().lower()
                if fmt:
                    artifact_formats.add(fmt)

    # 1. T3（最高风险：本机原生子进程、可执行脚本、stdio MCP 或本地可执行包格式）
    if kind in {"grpc_plugin", "bundle_plugin"}:
        return "T3"
    if effective_has_scripts:
        return "T3"
    if "stdio" in mcp_transports:
        return "T3"
    if any(p.startswith("mcp:stdio:") for p in perms):
        return "T3"
    if artifact_formats & {"mcpb", "npm_pkg", "pypi_pkg", "oci_pkg"}:
        return "T3"
    is_remote_only_mcp = bool(mcp_transports & {"http", "sse"}) or ("remote_mcp" in artifact_formats)
    if kind == "mcp_server" and not is_remote_only_mcp:
        return "T3"

    # 2. T2（沙箱隔离扩展：WASM 或 vpkg_zip 原生插件包）
    if kind == "wasm_plugin" or "vpkg_zip" in artifact_formats:
        return "T2"

    # 3. T1（远程 HTTP/SSE MCP，或声明了 network:* / mcp:remote:* 权限的 skill）
    if is_remote_only_mcp:
        return "T1"
    if any(p.startswith("network:") or p.startswith("mcp:remote:") for p in perms):
        return "T1"

    # 4. T0（纯静态声明式文档）
    return "T0"


def check_dir_no_symlinks(target_dir: Path, root: Path = ROOT) -> list[str]:
    errs: list[str] = []
    if target_dir.is_symlink():
        errs.append(f"{target_dir.relative_to(root)}: 目录本身不能是符号链接")
        return errs
    for item in target_dir.rglob("*"):
        if item.is_symlink():
            errs.append(f"{item.relative_to(root)}: 禁止包含符号链接")
    return errs


def _has_symlink_along_relative(base_dir: Path, rel_path: str) -> bool:
    if base_dir.is_symlink():
        return True
    cur = base_dir
    for part in Path(rel_path).parts:
        cur = cur / part
        if cur.is_symlink():
            return True
    return False


def validate_curated_entry(
    entry_dir: Path,
    expected_section: str,
    expected_kind_group: str,
    valid_categories: set[str],
    root: Path = ROOT,
) -> tuple[dict[str, Any] | None, list[str]]:
    """校验 registry/{plugins,mcps,skills}/<namespace>/<slug>/ 单个双区精选条目。"""
    errs: list[str] = []
    rel = entry_dir.relative_to(root)
    label = f"{rel}/listing.json"
    errs.extend(check_dir_no_symlinks(entry_dir, root=root))

    listing_path = entry_dir / "listing.json"
    overview_path = entry_dir / "OVERVIEW.md"
    if not listing_path.is_file() or listing_path.is_symlink():
        errs.append(f"{rel}: 缺少常规文件 listing.json")
        return None, errs
    if not overview_path.is_file() or overview_path.is_symlink():
        errs.append(f"{rel}: 缺少受控详情文档 OVERVIEW.md")
        return None, errs

    listing_raw_text = listing_path.read_text(encoding="utf-8")
    errs.extend(scan_secrets(listing_raw_text, label))
    try:
        listing = json.loads(listing_raw_text)
    except json.JSONDecodeError as exc:
        errs.append(f"{label}: JSON 解析失败: {exc}")
        return None, errs

    if not isinstance(listing, dict):
        errs.append(f"{label}: 顶层必须是 JSON 对象")
        return None, errs

    overview_text = overview_path.read_text(encoding="utf-8")
    errs.extend(validate_overview_markdown(overview_text, f"{rel}/OVERVIEW.md"))

    expected_id = f"{entry_dir.parent.name}/{entry_dir.name}"
    lid = listing.get("id", "")
    if not isinstance(lid, str) or not MARKET_LISTING_ID_RE.match(lid):
        errs.append(f"{label}: id {lid!r} 必须匹配 <namespace>/<slug>")
    elif lid != expected_id:
        errs.append(f"{label}: id {lid!r} 与目录路径 {expected_id!r} 不一致")

    if listing.get("schemaVersion") != 1:
        errs.append(f"{label}: schemaVersion 必须为 1")

    section = listing.get("section")
    if section != expected_section:
        errs.append(f"{label}: section 应为 {expected_section!r}，实际为 {section!r}")

    kind = listing.get("kind")
    if kind not in VALID_KINDS:
        errs.append(f"{label}: 非法 kind={kind!r}")
    elif expected_kind_group == "skills" and kind != "skill":
        errs.append(f"{label}: registry/skills/ 下条目 kind 必须为 'skill'")
    elif expected_kind_group == "mcps" and kind != "mcp_server":
        errs.append(f"{label}: registry/mcps/ 下条目 kind 必须为 'mcp_server'")
    elif expected_kind_group == "plugins" and kind not in {"wasm_plugin", "grpc_plugin", "bundle_plugin"}:
        errs.append(f"{label}: registry/plugins/ 下条目 kind 必须为插件形态")

    for req_str in ("displayName", "summary", "license", "repository"):
        val = listing.get(req_str)
        if not isinstance(val, str) or not val.strip():
            errs.append(f"{label}: 缺少必填字符串字段 {req_str!r}")

    repo = listing.get("repository", "")
    if isinstance(repo, str) and repo and not repo.startswith("https://"):
        errs.append(f"{label}: repository 必须为 https:// 地址")

    badge = listing.get("verificationBadge")
    if badge not in VALID_BADGES:
        errs.append(f"{label}: 非法 verificationBadge={badge!r}")

    cats = listing.get("categories")
    if not isinstance(cats, list) or not cats:
        errs.append(f"{label}: categories 必须为非空数组")
    else:
        for c in cats:
            if c not in valid_categories:
                errs.append(f"{label}: 未知分类 {c!r}")

    forbid_artifact_reason = f"kind={kind!r}" if kind in {"mcp_server", "skill"} else None
    _, _, ab_errs = validate_abilities_dict(
        listing.get("abilities"),
        label,
        required=False,
        forbid_artifact_reason=forbid_artifact_reason,
    )
    errs.extend(ab_errs)
    errs.extend(validate_permission_list(listing.get("permissions"), label))

    has_scripts = False
    if kind == "skill":
        skill_md_path = entry_dir / "SKILL.md"
        if not skill_md_path.is_file() or skill_md_path.is_symlink():
            errs.append(f"{rel}: skill 类型条目必须包含 SKILL.md")
        else:
            skill_text = skill_md_path.read_text(encoding="utf-8")
            errs.extend(validate_skill_markdown(skill_text, f"{rel}/SKILL.md"))

        scripts_dir = entry_dir / "scripts"
        if scripts_dir.is_dir() and any(scripts_dir.rglob("*")):
            has_scripts = True

        total_bytes = sum(p.stat().st_size for p in entry_dir.rglob("*") if p.is_file())
        if total_bytes > MAX_SKILL_BUNDLE_BYTES:
            errs.append(f"{rel}: 技能目录总大小 {total_bytes} B 超出 5 MiB 上限")

    for idx, srv in enumerate(listing.get("mcpServers") or []):
        if not isinstance(srv, dict):
            errs.append(f"{label}: mcpServers[{idx}] 元素必须为对象")
            continue
        srv_id = srv.get("id")
        if srv_id is not None:
            if not isinstance(srv_id, str) or "__" in srv_id or not MCP_ID_RE.match(srv_id):
                errs.append(f"{label}: mcpServers[{idx}].id {srv_id!r} 非法（禁止为空或包含 '__'）")
        cwd = srv.get("cwd")
        if cwd is not None:
            if not isinstance(cwd, str) or "\x00" in cwd or "\\" in cwd:
                errs.append(f"{label}: mcpServers[{idx}].cwd {cwd!r} 非法")
            elif cwd.strip() and not os.path.isabs(cwd.strip()):
                if ".." in Path(cwd.strip()).parts:
                    errs.append(f"{label}: mcpServers[{idx}].cwd {cwd!r} 禁止使用 '..' 逃逸")
                elif _has_symlink_along_relative(entry_dir, cwd.strip()):
                    errs.append(f"{label}: mcpServers[{idx}].cwd {cwd!r} 禁止包含符号链接")
        transport = str(srv.get("transport") or "").strip().lower()
        if transport in {"http", "sse"}:
            url = str(srv.get("url") or "").strip()
            if not url or is_private_or_loopback_host(url):
                errs.append(f"{label}: 远程 MCP 地址 {url!r} 必须为公网 HTTPS（禁止回环或内网地址）")
        elif transport == "stdio":
            if not str(srv.get("command") or "").strip():
                errs.append(f"{label}: stdio MCP 必须声明 command")
        else:
            errs.append(f"{label}: 不支持的 MCP transport={transport!r}")

    for env_req in listing.get("envRequirements") or []:
        if not isinstance(env_req, dict) or not ENV_NAME_RE.match(str(env_req.get("name") or "")):
            errs.append(f"{label}: 非法 envRequirements.name={env_req!r}")

    versions = listing.get("versions")
    if not isinstance(versions, list) or not versions:
        errs.append(f"{label}: versions 必须为非空数组")
        return None, errs

    latest_version = ""
    updated_at = ""
    for ver in versions:
        if not isinstance(ver, dict):
            errs.append(f"{label}: versions 元素必须为对象")
            continue
        vnum = str(ver.get("version") or "")
        if not SEMVER_RE.match(vnum):
            errs.append(f"{label}: 非法 version={vnum!r}")
        vstatus = str(ver.get("status") or "live")
        if vstatus not in VALID_STATUSES:
            errs.append(f"{label}: 非法 version.status={vstatus!r}")
        if not latest_version and vstatus == "live":
            latest_version = vnum
            updated_at = str(ver.get("publishedAt") or "")
        arts = ver.get("artifacts")
        if not isinstance(arts, list) or not arts:
            errs.append(f"{label}: 版本 {vnum} 缺少 artifacts")
            continue
        for art in arts:
            if not isinstance(art, dict):
                errs.append(f"{label}: artifact 必须为对象")
                continue
            target = str(art.get("target") or "")
            fmt = str(art.get("format") or "")
            if target not in VALID_TARGETS:
                errs.append(f"{label}: 非法 artifact.target={target!r}")
            if fmt not in VALID_FORMATS:
                errs.append(f"{label}: 非法 artifact.format={fmt!r}")
            sha = art.get("sha256")
            if sha is not None and (not isinstance(sha, str) or not SHA256_RE.match(sha)):
                errs.append(f"{label}: 非法 artifact.sha256={sha!r}（须为 64 位小写 hex）")

            for url_key in ("url", "mirrorUrl"):
                raw_u = art.get(url_key)
                if raw_u is not None:
                    if not isinstance(raw_u, str) or has_duplicate_releases_segment(raw_u):
                        errs.append(f"{label}: 产物 {url_key} {raw_u!r} 包含非法重复路径段 '/releases/releases/'")

            if fmt == "remote_mcp":
                art_url = str(art.get("url") or "").strip()
                if not art_url or is_private_or_loopback_host(art_url):
                    errs.append(f"{label}: remote_mcp 产物 URL {art_url!r} 必须为公网 HTTPS（禁止回环或内网地址）")
            elif fmt in {"vpkg_zip", "mcpb", "skill_zip"}:
                art_url = str(art.get("url") or "").strip()
                if not art_url.startswith("https://") or is_private_or_loopback_host(art_url):
                    errs.append(f"{label}: {fmt} 产物必须声明公网 https:// url（禁止回环或内网地址）")

    if not latest_version and versions and isinstance(versions[0], dict):
        latest_version = str(versions[0].get("version") or "0.1.0")
        updated_at = str(versions[0].get("publishedAt") or "")

    wire_item: dict[str, Any] = {
        "schemaVersion": 1,
        "id": lid,
        "section": section,
        "kind": kind,
        "displayName": listing["displayName"],
        "summary": listing["summary"],
        "author": listing.get("author") or "Verdor Community",
        "categories": listing.get("categories", []),
        "tags": listing.get("tags", []),
        "license": listing.get("license", "MIT"),
        "homepage": listing.get("homepage") or listing.get("repository", ""),
        "repository": listing.get("repository", ""),
        "overviewMarkdown": overview_text.strip(),
        "trustTier": derive_trust_tier(listing, has_scripts=has_scripts),
        "verificationBadge": badge,
        "latestVersion": latest_version,
        "updatedAt": updated_at,
        "status": listing.get("status") or "live",
        "hasScripts": has_scripts,
        "compat": listing.get("compat") or {"minDaemonVersion": "0.1.0", "minPluginProtocol": 1},
        "abilities": listing.get("abilities") or {"provides": [], "uses": []},
        "permissions": listing.get("permissions", []),
        "mcpServers": listing.get("mcpServers", []),
        "envRequirements": listing.get("envRequirements", []),
        "versions": versions,
    }
    return wire_item, errs


def convert_legacy_plugin_to_market_item(entry: dict[str, Any], root: Path = ROOT) -> dict[str, Any] | None:
    """将现有 official/ 与 community/ 中的可安装插件投影为 verdor-market.v1 ListingWire。

    安全红线（BUG 0183）：
    1. 严禁拿 manifest.json 的 manifestSha256 冒充 .zip 安装包 sha256；
    2. 合成或归一化 GitHub Release URL 时必须剥离尾部 /releases（及 /releases/download），杜绝 /releases/releases/download/；
    3. 当 legacy 条目尚未提供具备真实独立 sha256 的 source.artifacts 时，不得生成假哈希的 live 产物，
       投影状态统一设为 'unlisted' 且 artifacts 置空，防止线上 GET /api/v1/catalog 暴露 404 死链。
    """
    if not entry.get("installable", True) or entry.get("channel") == "builtin":
        return None

    pid = str(entry["id"])
    channel = str(entry.get("channel") or "community")
    namespace = "verdor" if channel == "official" else "community"
    listing_id = f"{namespace}/{pid}"

    runtime_kind = str(entry.get("runtimeKind") or "grpc")
    if runtime_kind == "wasm":
        section, kind = "plugins", "wasm_plugin"
    elif runtime_kind == "mcp":
        section, kind = "mcp_skills", "mcp_server"
    elif runtime_kind == "assets":
        section, kind = "plugins", "bundle_plugin"
    else:
        section, kind = "plugins", "grpc_plugin"

    badge = "official" if channel == "official" else ("verified" if entry.get("verified") else "community")

    author_raw = entry.get("author")
    if isinstance(author_raw, dict):
        author_name = str(author_raw.get("name") or author_raw.get("github") or "Verdor")
    else:
        author_name = str(author_raw or "Verdor")

    entry_path = root / str(entry.get("entryPath") or "")
    overview_md = ""
    if (entry_path / "OVERVIEW.md").is_file():
        overview_md = (entry_path / "OVERVIEW.md").read_text(encoding="utf-8").strip()
    elif (entry_path / "README.md").is_file():
        overview_md = (entry_path / "README.md").read_text(encoding="utf-8").strip()

    version = str(entry.get("version") or "0.1.0")
    manifest_sha = str(entry.get("manifestSha256") or "").strip().lower()
    source_meta = entry.get("source") if isinstance(entry.get("source"), dict) else {}
    base_url = str(source_meta.get("releaseUrl") or entry.get("repository") or "https://github.com/VerdorAI/VerdorPlugins")
    artifacts_map = source_meta.get("artifacts") if isinstance(source_meta.get("artifacts"), dict) else {}

    wire_artifacts: list[dict[str, Any]] = []
    seen_native_shas: set[str] = set()
    artifacts_valid = bool(artifacts_map)
    for plat, art_info in sorted(artifacts_map.items()):
        if not isinstance(art_info, dict):
            artifacts_valid = False
            break
        art_sha = str(art_info.get("sha256") or "").strip().lower()
        if not SHA256_RE.match(art_sha) or (manifest_sha and art_sha == manifest_sha):
            artifacts_valid = False
            break
        raw_url = str(art_info.get("url") or "").strip()
        if not raw_url:
            raw_url = build_github_release_asset_url(base_url, version, pid, str(plat))
        if (
            not raw_url.startswith("https://")
            or has_duplicate_releases_segment(raw_url)
            or is_private_or_loopback_host(raw_url)
        ):
            artifacts_valid = False
            break
        target = str(plat).replace("/", "-")
        if target not in VALID_TARGETS:
            artifacts_valid = False
            break
        if target != "any":
            if art_sha in seen_native_shas:
                artifacts_valid = False
                break
            seen_native_shas.add(art_sha)
        wire_artifacts.append(
            {
                "target": target,
                "format": "vpkg_zip",
                "url": raw_url,
                "sha256": art_sha,
            }
        )

    if not artifacts_valid:
        wire_artifacts = []

    item_status = "live" if wire_artifacts else "unlisted"
    permissions = list(entry.get("permissions") or [])
    listing_stub = {
        "kind": kind,
        "permissions": permissions,
        "versions": [{"artifacts": wire_artifacts}],
    }
    return {
        "schemaVersion": 1,
        "id": listing_id,
        "section": section,
        "kind": kind,
        "displayName": str(entry.get("name") or pid),
        "summary": str(entry.get("summary") or ""),
        "author": author_name,
        "categories": list(entry.get("categories") or []),
        "tags": list(entry.get("tags") or []),
        "license": str(entry.get("license") or "MIT"),
        "homepage": str(entry.get("homepage") or entry.get("repository") or ""),
        "repository": str(entry.get("repository") or ""),
        "overviewMarkdown": overview_md,
        "trustTier": derive_trust_tier(listing_stub),
        "verificationBadge": badge,
        "latestVersion": version,
        "updatedAt": "2026-12-12T00:00:00Z",
        "status": item_status,
        "hasScripts": False,
        "compat": {"minDaemonVersion": "0.1.0", "minPluginProtocol": 1},
        "abilities": entry.get("abilities") or {"provides": [], "uses": []},
        "permissions": permissions,
        "mcpServers": [],
        "envRequirements": [],
        "versions": [
            {
                "version": version,
                "publishedAt": "2026-12-12T00:00:00Z",
                "status": item_status,
                "minDaemonVersion": "0.1.0",
                "minPluginProtocol": 1,
                "artifacts": wire_artifacts,
            }
        ],
    }


def collect_curated_market_entries(
    valid_categories: set[str],
    root: Path = ROOT,
) -> tuple[list[dict[str, Any]], list[str]]:
    """扫描并校验 registry/{plugins,mcps,skills}/<namespace>/<slug>/ 下的全部双区精选条目。"""
    items: list[dict[str, Any]] = []
    errors: list[str] = []
    seen_ids: set[str] = set()

    groups = (
        ("plugins", "plugins", "plugins"),
        ("mcps", "mcp_skills", "mcps"),
        ("skills", "mcp_skills", "skills"),
    )
    for subdir, expected_section, kind_group in groups:
        base = root / "registry" / subdir
        if not base.is_dir():
            continue
        for ns_dir in sorted(base.iterdir()):
            if not ns_dir.is_dir() or ns_dir.name.startswith("."):
                continue
            for slug_dir in sorted(ns_dir.iterdir()):
                if not slug_dir.is_dir() or slug_dir.name.startswith("."):
                    continue
                item, errs = validate_curated_entry(
                    slug_dir,
                    expected_section=expected_section,
                    expected_kind_group=kind_group,
                    valid_categories=valid_categories,
                    root=root,
                )
                errors.extend(errs)
                if item is not None:
                    if item["id"] in seen_ids:
                        errors.append(f"重复的双区市场条目 ID {item['id']!r}")
                    else:
                        seen_ids.add(item["id"])
                        items.append(item)
    return items, errors


def load_advisories(root: Path = ROOT) -> tuple[list[dict[str, Any]], list[str]]:
    adv_path = root / "registry" / "advisories.json"
    if not adv_path.is_file():
        return [], []
    if adv_path.is_symlink():
        return [], ["registry/advisories.json 禁止为符号链接"]
    try:
        data = json.loads(adv_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [], [f"registry/advisories.json JSON 解析失败: {exc}"]
    advs = data.get("advisories", [])
    if not isinstance(advs, list):
        return [], ["registry/advisories.json: advisories 必须为数组"]
    return advs, []


def build_market_snapshot(
    legacy_entries: list[dict[str, Any]],
    curated_items: list[dict[str, Any]],
    advisories: list[dict[str, Any]],
    root: Path = ROOT,
) -> dict[str, Any]:
    """构建对齐 VerdorDaemon market.SnapshotWire 的双区市场静态快照 verdor-market.index.json。"""
    merged_by_id: dict[str, dict[str, Any]] = {}

    for entry in legacy_entries:
        wire = convert_legacy_plugin_to_market_item(entry, root=root)
        if wire is not None:
            merged_by_id[wire["id"]] = wire

    # 精选目录优先覆盖同 ID 条目（design/0037 §二.6）
    for item in curated_items:
        merged_by_id[item["id"]] = item

    badge_rank = {"official": 0, "verified": 1, "upstream": 2, "community": 3}
    items = sorted(
        merged_by_id.values(),
        key=lambda x: (badge_rank.get(str(x.get("verificationBadge")), 9), str(x.get("section")), str(x.get("id"))),
    )

    return {
        "schemaVersion": 1,
        "protocol": "verdor-market.v1",
        "sourceName": "Verdor 官方市场",
        "items": items,
        "advisories": advisories,
    }
