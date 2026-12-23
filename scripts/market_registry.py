#!/usr/bin/env python3
"""VerdorPlugins 双区市场校验器、4 类安全 PR 门禁与 verdor-market.v1 快照构建器（零外部依赖）。

对应设计：VerdorDocument/engineering/design/0037-product-verdor-plugins-marketplace-design.md
线协议对齐：VerdorDaemon/internal/plugin/market/types.go (SnapshotWire / ListingWire)
"""

from __future__ import annotations

import ipaddress
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent

MARKET_LISTING_ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}/[a-z][a-z0-9-]{1,47}$")
SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$")
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")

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
    r"```[^\n]*\n[\s\S]*?\b(?:npm\s+install|npm\s+i\b|pnpm\s+add|yarn\s+add|pip\s+install|verdor\s+market\s+install|git\s+clone|curl\s+[^\n]*\|\s*(?:ba)?sh)\b[\s\S]*?```",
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


def is_private_or_loopback_host(url: str) -> bool:
    """拦截远程 MCP / 下载地址中的回环地址、内网 IP 与非 HTTPS 明文地址。"""
    parsed = urlparse(url.strip())
    if parsed.scheme != "https":
        return True
    host = (parsed.hostname or "").strip().lower()
    if not host or host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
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
    """严格对齐 VerdorDaemon internal/plugin/market/verifier.go 静态推导不可伪造 trustTier (T0–T3)。"""
    kind = str(listing.get("kind") or "").strip().lower()
    if kind in {"grpc_plugin", "bundle_plugin"}:
        return "T3"
    if kind == "wasm_plugin":
        return "T2"

    mcps = listing.get("mcpServers") or []
    if isinstance(mcps, list) and mcps:
        for srv in mcps:
            if isinstance(srv, dict) and str(srv.get("transport") or "").strip().lower() == "stdio":
                return "T3"
        return "T1"

    versions = listing.get("versions") or []
    if isinstance(versions, list):
        for ver in versions:
            if not isinstance(ver, dict):
                continue
            for art in ver.get("artifacts") or []:
                if not isinstance(art, dict):
                    continue
                fmt = str(art.get("format") or "").strip().lower()
                if fmt in {"mcpb", "npm_pkg", "pypi_pkg", "oci_pkg"}:
                    return "T3"
                if fmt == "remote_mcp":
                    return "T1"

    if kind == "mcp_server":
        return "T3"
    if has_scripts:
        return "T3"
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
    errs.extend(scan_secrets(listing_raw_text, f"{rel}/listing.json"))
    try:
        listing = json.loads(listing_raw_text)
    except json.JSONDecodeError as exc:
        errs.append(f"{rel}/listing.json: JSON 解析失败: {exc}")
        return None, errs

    if not isinstance(listing, dict):
        errs.append(f"{rel}/listing.json: 顶层必须是 JSON 对象")
        return None, errs

    overview_text = overview_path.read_text(encoding="utf-8")
    errs.extend(validate_overview_markdown(overview_text, f"{rel}/OVERVIEW.md"))

    expected_id = f"{entry_dir.parent.name}/{entry_dir.name}"
    lid = listing.get("id", "")
    if not isinstance(lid, str) or not MARKET_LISTING_ID_RE.match(lid):
        errs.append(f"{rel}/listing.json: id {lid!r} 必须匹配 <namespace>/<slug>")
    elif lid != expected_id:
        errs.append(f"{rel}/listing.json: id {lid!r} 与目录路径 {expected_id!r} 不一致")

    if listing.get("schemaVersion") != 1:
        errs.append(f"{rel}/listing.json: schemaVersion 必须为 1")

    section = listing.get("section")
    if section != expected_section:
        errs.append(f"{rel}/listing.json: section 应为 {expected_section!r}，实际为 {section!r}")

    kind = listing.get("kind")
    if kind not in VALID_KINDS:
        errs.append(f"{rel}/listing.json: 非法 kind={kind!r}")
    elif expected_kind_group == "skills" and kind != "skill":
        errs.append(f"{rel}/listing.json: registry/skills/ 下条目 kind 必须为 'skill'")
    elif expected_kind_group == "mcps" and kind != "mcp_server":
        errs.append(f"{rel}/listing.json: registry/mcps/ 下条目 kind 必须为 'mcp_server'")
    elif expected_kind_group == "plugins" and kind not in {"wasm_plugin", "grpc_plugin", "bundle_plugin"}:
        errs.append(f"{rel}/listing.json: registry/plugins/ 下条目 kind 必须为插件形态")

    for req_str in ("displayName", "summary", "license", "repository"):
        val = listing.get(req_str)
        if not isinstance(val, str) or not val.strip():
            errs.append(f"{rel}/listing.json: 缺少必填字符串字段 {req_str!r}")

    repo = listing.get("repository", "")
    if isinstance(repo, str) and repo and not repo.startswith("https://"):
        errs.append(f"{rel}/listing.json: repository 必须为 https:// 地址")

    badge = listing.get("verificationBadge")
    if badge not in VALID_BADGES:
        errs.append(f"{rel}/listing.json: 非法 verificationBadge={badge!r}")

    cats = listing.get("categories")
    if not isinstance(cats, list) or not cats:
        errs.append(f"{rel}/listing.json: categories 必须为非空数组")
    else:
        for c in cats:
            if c not in valid_categories:
                errs.append(f"{rel}/listing.json: 未知分类 {c!r}")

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

    for srv in listing.get("mcpServers") or []:
        if not isinstance(srv, dict):
            errs.append(f"{rel}/listing.json: mcpServers 元素必须为对象")
            continue
        transport = str(srv.get("transport") or "").strip().lower()
        if transport in {"http", "sse"}:
            url = str(srv.get("url") or "").strip()
            if not url or is_private_or_loopback_host(url):
                errs.append(f"{rel}/listing.json: 远程 MCP 地址 {url!r} 必须为公网 HTTPS（禁止回环或内网地址）")
        elif transport == "stdio":
            if not str(srv.get("command") or "").strip():
                errs.append(f"{rel}/listing.json: stdio MCP 必须声明 command")
        else:
            errs.append(f"{rel}/listing.json: 不支持的 MCP transport={transport!r}")

    for env_req in listing.get("envRequirements") or []:
        if not isinstance(env_req, dict) or not ENV_NAME_RE.match(str(env_req.get("name") or "")):
            errs.append(f"{rel}/listing.json: 非法 envRequirements.name={env_req!r}")

    versions = listing.get("versions")
    if not isinstance(versions, list) or not versions:
        errs.append(f"{rel}/listing.json: versions 必须为非空数组")
        return None, errs

    latest_version = ""
    updated_at = ""
    for ver in versions:
        if not isinstance(ver, dict):
            errs.append(f"{rel}/listing.json: versions 元素必须为对象")
            continue
        vnum = str(ver.get("version") or "")
        if not SEMVER_RE.match(vnum):
            errs.append(f"{rel}/listing.json: 非法 version={vnum!r}")
        vstatus = str(ver.get("status") or "live")
        if vstatus not in VALID_STATUSES:
            errs.append(f"{rel}/listing.json: 非法 version.status={vstatus!r}")
        if not latest_version and vstatus == "live":
            latest_version = vnum
            updated_at = str(ver.get("publishedAt") or "")
        arts = ver.get("artifacts")
        if not isinstance(arts, list) or not arts:
            errs.append(f"{rel}/listing.json: 版本 {vnum} 缺少 artifacts")
            continue
        for art in arts:
            if not isinstance(art, dict):
                errs.append(f"{rel}/listing.json: artifact 必须为对象")
                continue
            target = str(art.get("target") or "")
            fmt = str(art.get("format") or "")
            if target not in VALID_TARGETS:
                errs.append(f"{rel}/listing.json: 非法 artifact.target={target!r}")
            if fmt not in VALID_FORMATS:
                errs.append(f"{rel}/listing.json: 非法 artifact.format={fmt!r}")
            sha = art.get("sha256")
            if sha is not None and (not isinstance(sha, str) or not SHA256_RE.match(sha)):
                errs.append(f"{rel}/listing.json: 非法 artifact.sha256={sha!r}（须为 64 位小写 hex）")
            if fmt == "remote_mcp":
                art_url = str(art.get("url") or "").strip()
                if not art_url or is_private_or_loopback_host(art_url):
                    errs.append(f"{rel}/listing.json: remote_mcp 产物 URL {art_url!r} 必须为公网 HTTPS")
            elif fmt in {"vpkg_zip", "mcpb", "skill_zip"}:
                art_url = str(art.get("url") or "").strip()
                if not art_url.startswith("https://"):
                    errs.append(f"{rel}/listing.json: {fmt} 产物必须声明 https:// url")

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
    """将现有 official/ 与 community/ 中的可安装插件自动投影为 verdor-market.v1 ListingWire。"""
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
    source_meta = entry.get("source") if isinstance(entry.get("source"), dict) else {}
    artifacts_map = source_meta.get("artifacts") if isinstance(source_meta.get("artifacts"), dict) else {}
    wire_artifacts: list[dict[str, Any]] = []
    for plat, art_info in sorted(artifacts_map.items()):
        if isinstance(art_info, dict) and art_info.get("url"):
            wire_artifacts.append(
                {
                    "target": str(plat).replace("/", "-"),
                    "format": "vpkg_zip",
                    "url": str(art_info["url"]),
                    "sha256": str(art_info.get("sha256") or ""),
                }
            )
    if not wire_artifacts:
        platforms = entry.get("platforms") or ["any"]
        base_url = str(source_meta.get("releaseUrl") or entry.get("repository") or "https://github.com/VerdorAI/VerdorPlugins")
        for plat in platforms:
            wire_artifacts.append(
                {
                    "target": str(plat).replace("/", "-"),
                    "format": "vpkg_zip",
                    "url": f"{base_url.rstrip('/')}/releases/download/v{version}/{pid}-{version}-{str(plat).replace('/', '-')}.zip",
                    "sha256": str(entry.get("manifestSha256") or ""),
                }
            )

    listing_stub = {"kind": kind, "versions": [{"artifacts": wire_artifacts}]}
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
        "status": "live",
        "hasScripts": False,
        "compat": {"minDaemonVersion": "0.1.0", "minPluginProtocol": 1},
        "abilities": entry.get("abilities") or {"provides": [], "uses": []},
        "permissions": list(entry.get("permissions") or []),
        "mcpServers": [],
        "envRequirements": [],
        "versions": [
            {
                "version": version,
                "publishedAt": "2026-12-12T00:00:00Z",
                "status": "live",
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
