-- VerdorPlugins Cloudflare D1 初始化迁移脚本（依据 design/0037 §二.5）
-- 存储双区市场条目（plugins / mcp_skills）、版本资产、全文检索索引、安全通告与上游同步游标。

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS listings (
    id TEXT PRIMARY KEY,
    section TEXT NOT NULL CHECK (section IN ('plugins', 'mcp_skills')),
    kind TEXT NOT NULL CHECK (kind IN ('wasm_plugin', 'grpc_plugin', 'bundle_plugin', 'mcp_server', 'skill')),
    display_name TEXT NOT NULL,
    summary TEXT NOT NULL,
    author TEXT NOT NULL,
    categories_json TEXT NOT NULL DEFAULT '[]',
    tags_json TEXT NOT NULL DEFAULT '[]',
    license TEXT NOT NULL DEFAULT '',
    homepage TEXT NOT NULL DEFAULT '',
    repository TEXT NOT NULL DEFAULT '',
    icon_url TEXT NOT NULL DEFAULT '',
    overview_markdown TEXT NOT NULL DEFAULT '',
    trust_tier TEXT NOT NULL CHECK (trust_tier IN ('T0', 'T1', 'T2', 'T3')),
    verification_badge TEXT NOT NULL CHECK (verification_badge IN ('official', 'verified', 'community')),
    latest_version TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    popular_score INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'live' CHECK (status IN ('live', 'unlisted', 'yanked')),
    has_scripts INTEGER NOT NULL DEFAULT 0,
    origin_kind TEXT NOT NULL DEFAULT 'curated' CHECK (origin_kind IN ('curated', 'upstream')),
    compat_json TEXT NOT NULL DEFAULT '{}',
    abilities_json TEXT NOT NULL DEFAULT '{}',
    permissions_json TEXT NOT NULL DEFAULT '[]',
    mcp_servers_json TEXT NOT NULL DEFAULT '[]',
    env_requirements_json TEXT NOT NULL DEFAULT '[]',
    payload_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_listings_section_status
    ON listings (section, status, popular_score DESC, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_listings_kind_tier
    ON listings (kind, trust_tier, verification_badge);

CREATE TABLE IF NOT EXISTS listing_versions (
    listing_id TEXT NOT NULL,
    version TEXT NOT NULL,
    published_at TEXT NOT NULL DEFAULT '',
    release_notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'live' CHECK (status IN ('live', 'unlisted', 'yanked')),
    min_daemon_version TEXT NOT NULL DEFAULT '',
    min_plugin_protocol INTEGER NOT NULL DEFAULT 1,
    has_scripts INTEGER NOT NULL DEFAULT 0,
    payload_json TEXT NOT NULL,
    PRIMARY KEY (listing_id, version),
    FOREIGN KEY (listing_id) REFERENCES listings(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS version_artifacts (
    listing_id TEXT NOT NULL,
    version TEXT NOT NULL,
    target TEXT NOT NULL,
    format TEXT NOT NULL,
    url TEXT NOT NULL DEFAULT '',
    mirror_url TEXT NOT NULL DEFAULT '',
    package_ref TEXT NOT NULL DEFAULT '',
    sha256 TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    signature TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (listing_id, version, target, format),
    FOREIGN KEY (listing_id, version) REFERENCES listing_versions(listing_id, version) ON DELETE CASCADE
);

CREATE VIRTUAL TABLE IF NOT EXISTS listing_fts USING fts5(
    id UNINDEXED,
    display_name,
    summary,
    tags,
    categories,
    author,
    tokenize = 'unicode61'
);

CREATE TABLE IF NOT EXISTS advisories (
    listing_id TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('critical', 'high', 'medium', 'low')),
    reason TEXT NOT NULL,
    yanked INTEGER NOT NULL DEFAULT 0,
    affected_versions_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (listing_id, severity, reason)
);

CREATE TABLE IF NOT EXISTS upstream_sync_state (
    source_id TEXT PRIMARY KEY,
    cursor TEXT NOT NULL DEFAULT '',
    etag TEXT NOT NULL DEFAULT '',
    last_synced_at TEXT NOT NULL DEFAULT '',
    item_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT ''
);
