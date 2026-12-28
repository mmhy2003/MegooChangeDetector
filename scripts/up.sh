#!/usr/bin/env bash
# Starts everything, waits until it works, and says where to find it.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -e .env ] || { echo "There's no .env yet. Run: make setup"; exit 1; }

# What's set in the shell counts more than .env, as it does for Docker Compose.
setting() {
  local value=${!1:-}
  [ -n "$value" ] || value=$(sed -n "s/^$1=//p" .env | tail -n 1)
  echo "${value:-$2}"
}
docker compose up -d --build --wait --remove-orphans
# Compose leaves a container running when its profile is turned off.
case ",$(setting COMPOSE_PROFILES "")," in
  *,cloudflare,*) ;;
  *) docker compose --progress quiet --profile cloudflare rm --stop --force flaresolverr > /dev/null 2>&1 || true ;;
esac

address=$(setting SITE_ADDRESS :80)
port=$(setting HTTP_PORT 80)
if [ "$port" = 80 ]; then port=""; else port=":$port"; fi

echo
case $address in
  :*) echo "Change Detector is running at http://localhost$port"
      echo "From other devices, use this computer's network address instead of localhost." ;;
  http*) echo "Change Detector is running at $address" ;;
  *) echo "Change Detector is running at https://$address" ;;
esac
if code=$(docker compose exec -T api python -m app.cli setup-code); then
  echo "Open it to create your account. Your setup code is: $code"
fi
