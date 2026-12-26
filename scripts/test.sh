#!/usr/bin/env bash
# Runs every group of tests side by side, each with its own containers.
#   scripts/test.sh                  everything
#   scripts/test.sh backend e2e      only these
set -uo pipefail
cd "$(dirname "$0")/.."

group() { docker compose --progress quiet -p "megoo-test-$1" "${@:2}"; }

run_backend() { group backend -f compose.test.yaml run --rm --build -T backend-tests; }
run_pages() { group pages -f compose.test.yaml up -d --build --wait browser testsite db && group pages -f compose.test.yaml run --rm --build -T page-tests; }
run_frontend() { group frontend -f compose.test.yaml run --rm --build -T frontend-tests; }
run_testsite() { group testsite -f compose.test.yaml run --rm --build -T testsite-tests; }
run_setup() { scripts/test-setup.sh; }

# The setup screen sends people to `make logs`, which shows the last 100 lines.
setup_code_is_easy_to_find() {
  group e2e "$@" logs --tail 100 api | grep -q "Setup code: " && return
  echo "FAILED: the setup code is no longer in the last 100 lines of the log"; return 1
}

E2E=(-f compose.yaml -f compose.e2e.yaml --env-file e2e/test.env)

# Each group of end-to-end tests has an installation of its own, so that they can run side by side.
e2e_tests() {
  # --profile: without it, the tests themselves would not be rebuilt
  group "$1" "${E2E[@]}" --profile test build && group "$1" "${E2E[@]}" up -d --wait caddy checker testsite &&
    group "$1" "${E2E[@]}" run --rm -T --no-deps -e GROUP="$2" e2e && return
  group "$1" "${E2E[@]}" logs --tail 20 api frontend checker caddy
  return 1
}

run_e2e_watching() { e2e_tests e2e_watching watching; }
run_e2e_watches() { e2e_tests e2e_watches watches; }
run_e2e_changes() { e2e_tests e2e_changes changes; }
run_e2e_alerts() { e2e_tests e2e_alerts alerts; }
run_e2e_logins() { e2e_tests e2e_logins logins && logs_have_no_secrets e2e_logins; }

# "correct horse" is also the password of the test site, and "demo-…" are its users and cookies.
logs_have_no_secrets() {
  group "$1" "${E2E[@]}" logs api checker browser frontend caddy db |
    grep -qF -e only-for-tests -e "correct horse" -e "correct%20horse" -e demo- || return 0
  echo "FAILED: a password, session or key is in the logs"; return 1
}

run_e2e() {
  # Only Caddy may be reachable from outside.
  docker compose --env-file e2e/test.env -f compose.yaml config --format json |
    docker run --rm -i node:24-slim node -e '
      const { services } = JSON.parse(require("fs").readFileSync(0));
      const open = Object.keys(services).filter((name) => services[name].ports?.length);
      if (open.join() !== "caddy") { console.log("FAILED: these publish ports:", open); process.exit(1); }
      // "make up" replaces a container when its image changes, but not when a file mounted into it does.
      const mounted = Object.keys(services).filter((name) => services[name].volumes?.some((v) => v.type === "bind"));
      // A page being watched could reach whatever shares a network with the browser.
      const near = Object.keys(services).filter((name) => "pages" in (services[name].networks ?? {}) && !["browser", "checker"].includes(name));
      if (near.length || Object.keys(services.browser.networks).join() !== "pages") { console.log("FAILED: within reach of the browser:", near); process.exit(1); }
      if (mounted.length) { console.log("FAILED: updates would not reach files mounted into:", mounted); process.exit(1); }' || return 1
  e2e_tests e2e account &&
    setup_code_is_easy_to_find "${E2E[@]}" &&
    logs_have_no_secrets e2e &&
    group e2e "${E2E[@]}" stop api &&
    group e2e "${E2E[@]}" run --rm -T --no-deps -e GROUP=api-down e2e
}

clean_up() {
  case $1 in
    e2e*) group "$1" "${E2E[@]}" --profile test down -v ;;
    setup) ;;
    *) group "$1" -f compose.test.yaml down -v ;;
  esac
}

groups=("$@"); [ $# -gt 0 ] || groups=(backend pages frontend testsite setup e2e e2e_watching e2e_watches e2e_changes e2e_alerts e2e_logins)
logs=$(mktemp -d)
pids=()
for name in "${groups[@]}"; do
  ("run_$name"; result=$?; clean_up "$name" > /dev/null 2>&1; exit $result) > "$logs/$name" 2>&1 &
  pids+=($!)
done

failed=()
for i in "${!groups[@]}"; do
  name=${groups[$i]}
  if wait "${pids[$i]}"; then
    echo "== $name: passed"; tail -n 3 "$logs/$name"
  else
    failed+=("$name"); echo "== $name: FAILED"; tail -n 400 "$logs/$name"
  fi
done
rm -r "$logs"
[ ${#failed[@]} = 0 ] || { echo; echo "Failed: ${failed[*]}"; exit 1; }
