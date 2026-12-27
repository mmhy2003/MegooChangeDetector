#!/usr/bin/env bash
# Tests scripts/setup.sh in a temporary folder.
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
folder=$(mktemp -d)
trap 'rm -r "$folder"' EXIT
cp "$repo/.env.example" "$folder"
cd "$folder"

fail() { echo "FAILED: $1"; exit 1; }
value() { sed -n "s/^$1=//p" .env; }

"$repo/scripts/setup.sh" "$folder" > /dev/null
[ "$(stat -c %a .env)" = 600 ] || fail ".env can be read by others"
for secret in SECRET_KEY POSTGRES_PASSWORD BROWSER_KEY ENCRYPTION_KEY; do
  [ "$(value $secret | wc -c)" -gt 32 ] || fail "$secret is missing or short"
done
[ "$(value SECRET_KEY)" != "$(value POSTGRES_PASSWORD)" ] || fail "both secrets are the same"

cp .env before
"$repo/scripts/setup.sh" "$folder" > /dev/null
cmp -s .env before || fail "running it again changed .env"

printf 'SITE_ADDRESS=example.com\nPOSTGRES_PASSWORD=mine\nSECRET_KEY=' > .env  # no newline at the end
"$repo/scripts/setup.sh" "$folder" > /dev/null
[ "$(value SITE_ADDRESS)" = example.com ] || fail "it changed the address"
[ "$(value POSTGRES_PASSWORD)" = mine ] || fail "it changed a password that was already there"
[ "$(value SECRET_KEY | wc -c)" -gt 32 ] || fail "it didn't fill in the empty key"
[ "$(grep -c '^SECRET_KEY=' .env)" = 1 ] || fail "SECRET_KEY is there twice"
[ "$(value ENCRYPTION_KEY | wc -c)" -gt 32 ] || fail "it didn't add a secret that's new in this version"
[ "$(ls -A | wc -l)" = 3 ] || fail "it left files behind: $(ls -A | xargs)"

"$repo/scripts/setup.sh" "$folder" | grep -F "$(value SECRET_KEY)" > /dev/null && fail "it prints secrets"
echo "setup.sh: all checks passed"
