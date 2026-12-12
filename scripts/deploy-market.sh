#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

: "${CLOUDFLARE_ACCOUNT_ID:?Missing Cloudflare account ID}"
: "${CLOUDFLARE_API_TOKEN:?Missing Cloudflare API token}"
: "${SYNC_HMAC_SECRET:?Missing market sync secret}"
placeholder=00000000-0000-0000-0000-000000000000
if [[ ! ${MARKET_D1_DATABASE_ID:-} =~ ^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$ || $MARKET_D1_DATABASE_ID == "$placeholder" ]]; then
  echo "Invalid MARKET_D1_DATABASE_ID" >&2
  exit 1
fi

# 保持 Wrangler 相对路径不变。密钥单独写入临时目录，避免打入静态门户。
umask 077
config=".wrangler-deploy-$$.toml"
secrets="$(mktemp -d)"
trap 'rm -f "$config" "$secrets/bindings.json"; rmdir "$secrets"' EXIT
grep -qx "database_id = \"$placeholder\"" wrangler.toml
sed "s/$placeholder/$MARKET_D1_DATABASE_ID/" wrangler.toml > "$config"
node -e 'console.log(JSON.stringify({SYNC_HMAC_SECRET: process.env.SYNC_HMAC_SECRET}))' > "$secrets/bindings.json"
unset SYNC_HMAC_SECRET

wrangler=(npx --yes wrangler@4.171.0)
"${wrangler[@]}" deploy --config "$config" --dry-run
"${wrangler[@]}" d1 migrations apply MARKET_DB --remote --config "$config"
"${wrangler[@]}" deploy --config "$config" --secrets-file "$secrets/bindings.json"
