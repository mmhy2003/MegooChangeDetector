#!/usr/bin/env bash
# Creates .env, or fills in what's missing. Never changes a value that's already there.
set -euo pipefail
cd "${1:-$(dirname "$0")/..}"
umask 077

if [ ! -e .env ]; then
  cp .env.example .env
  echo "Created .env"
fi
chmod 600 .env

random() { od -An -N32 -tx1 /dev/urandom | tr -d ' \n'; }

for secret in POSTGRES_PASSWORD SECRET_KEY BROWSER_KEY ENCRYPTION_KEY; do
  grep -qE "^$secret=.+" .env && continue
  others=$(grep -v "^$secret=" .env || true)
  # Written next to it and then moved, so that .env is never half written.
  printf '%s\n%s=%s\n' "$others" "$secret" "$(random)" > .env.new
  mv .env.new .env
  echo "Made a new $secret"
done
echo "Ready. Start the app with: make up"
