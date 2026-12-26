-- VerdorPlugins Cloudflare D1 增量迁移脚本（0002）
-- 放行 listings.verification_badge = 'upstream'（对齐 schemas/market-listing.schema.json 与 design/0037），
-- 并完整保留 listing_versions 与 version_artifacts 子表外键记录（兼容 Cloudflare D1 隐式事务）。

CREATE TABLE _mig_listing_versions AS SELECT * FROM listing_versions;
CREATE TABLE _mig_version_artifacts AS SELECT * FROM version_artifacts;

DROP TABLE version_artifacts;
DROP TABLE listing_versions;

CREATE TABLE listings_new (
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
    verification_badge TEXT NOT NULL CHECK (verification_badge IN ('official', 'verified', 'upstream', 'community')),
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

INSERT INTO listings_new (
    id, section, kind, display_name, summary, author,
    categories_json, tags_json, license, homepage, repository, icon_url,
    overview_markdown, trust_tier, verification_badge, latest_version,
    updated_at, popular_score, status, has_scripts, origin_kind,
    compat_json, abilities_json, permissions_json, mcp_servers_json,
    env_requirements_json, payload_json
)
SELECT
    id, section, kind, display_name, summary, author,
    categories_json, tags_json, license, homepage, repository, icon_url,
    overview_markdown, trust_tier, verification_badge, latest_version,
    updated_at, popular_score, status, has_scripts, origin_kind,
    compat_json, abilities_json, permissions_json, mcp_servers_json,
    env_requirements_json, payload_json
FROM listings;

DROP TABLE listings;
ALTER TABLE listings_new RENAME TO listings;

CREATE INDEX IF NOT EXISTS idx_listings_section_status
    ON listings (section, status, popular_score DESC, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_listings_kind_tier
    ON listings (kind, trust_tier, verification_badge);

CREATE TABLE listing_versions (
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

CREATE TABLE version_artifacts (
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

INSERT INTO listing_versions SELECT * FROM _mig_listing_versions;
INSERT INTO version_artifacts SELECT * FROM _mig_version_artifacts;

DROP TABLE _mig_version_artifacts;
DROP TABLE _mig_listing_versions;
