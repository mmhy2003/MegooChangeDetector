#!/usr/bin/env bash
# Runs every group of tests side by side, each with its own containers.
#   scripts/test.sh                  everything
#   scripts/test.sh backend e2e      only these
set -uo pipefail
cd "$(dirname "$0")/.."

group() { docker compose --progress quiet -p "megoo-test-$1" "${@:2}"; }

run_backend() { group backend -f compose.test.yaml run --rm --build -T backend-tests; }
page_tests() {
  group "$1" -f compose.test.yaml up -d --build --wait browser testsite db &&
    group "$1" -f compose.test.yaml run --rm --build -T page-tests pytest -q -n 16 --maxfail 30 "${@:2}"
}
# Two groups, because one browser can only do so much at once.
run_pages() { page_tests pages tests/pages --ignore-glob "*/test_checks*" --ignore-glob "*/test_automatic*"; }
run_checks() { page_tests checks tests/pages/test_checks.py tests/pages/test_checks_with_login.py tests/pages/test_automatic.py; }
# With the real FlareSolverr. Its log must not contain what it was given.
run_solver() {
  [ "$(grep -h "image: .*flaresolverr" compose.yaml compose.test.yaml | sort -u | wc -l)" = 1 ] ||
    { echo "FAILED: compose.yaml and compose.test.yaml have different versions of FlareSolverr"; return 1; }
  group solver -f compose.test.yaml up -d --build --wait browser testsite db flaresolverr &&
    group solver -f compose.test.yaml run --rm --build -T --no-deps solver-tests || return 1
  if group solver -f compose.test.yaml logs flaresolverr | grep -F -e secret- -e demo- -e cf_clearance > /dev/null; then
    echo "FAILED: a cookie is in FlareSolverr's log"; return 1
  fi
}
run_frontend() { group frontend -f compose.test.yaml run --rm --build -T frontend-tests; }
run_ai() { group ai -f compose.test.yaml run --rm --build -T ai-tests; }
run_fetcher() { group fetcher -f compose.test.yaml run --rm --build -T fetcher-tests; }
run_testsite() { group testsite -f compose.test.yaml run --rm --build -T testsite-tests; }
run_setup() { scripts/test-setup.sh; }
run_backup() { scripts/test-backup.sh; }

# No grep -q on logs: it stops reading at the first find, and with pipefail that counts as finding nothing.

# The setup screen sends people to `make logs`, which shows the last 100 lines.
setup_code_is_easy_to_find() {
  group e2e "$@" logs --tail 100 api | grep "Setup code: " > /dev/null && return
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
run_e2e_ready() { e2e_tests e2e_ready ready; }
run_e2e_pictures() { e2e_tests e2e_pictures pictures; }
run_e2e_watches() { e2e_tests e2e_watches watches; }
run_e2e_changes() { e2e_tests e2e_changes changes; }
run_e2e_alerts() { e2e_tests e2e_alerts alerts; }
# An API is watched without the browser. So also when that has stopped.
run_e2e_api() {
  group e2e_api "${E2E[@]}" up -d --build --wait fetcher && e2e_tests e2e_api api &&
    group e2e_api "${E2E[@]}" stop browser &&
    group e2e_api "${E2E[@]}" run --rm -T --no-deps -e GROUP=api-no-browser e2e &&
    logs_have_no_secrets e2e_api
}
run_e2e_cloudflare() {
  export COMPOSE_PROFILES=cloudflare  # as in .env
  group e2e_cloudflare "${E2E[@]}" up -d --wait flaresolverr && e2e_tests e2e_cloudflare cloudflare
}
run_e2e_ai() { group e2e_ai "${E2E[@]}" up -d --wait ai && e2e_tests e2e_ai ai && logs_have_no_secrets e2e_ai; }
# No screen may be forgotten.
run_e2e_screens() {
  diff <(cd frontend/src/app && find . -name page.tsx | sed 's,^\./,,' | sort) <(sed -n 's/^  "\(.*page\.tsx\)": .*/\1/p' e2e/tests/every-screen.spec.ts | sort) ||
    { echo "FAILED: the screens in every-screen.spec.ts aren't those of the frontend"; return 1; }
  group e2e_screens "${E2E[@]}" up -d --build --wait fetcher && e2e_tests e2e_screens screens
}
run_e2e_logins() { e2e_tests e2e_logins logins && logs_have_no_secrets e2e_logins; }

# "correct horse" is also the password of the test site, and "demo-…" are its users and cookies.
logs_have_no_secrets() {
  group "$1" "${E2E[@]}" logs api checker browser frontend caddy db ai fetcher |
    grep -F -e only-for-tests -e sk-SECRET -e "correct horse" -e "correct%20horse" -e demo- > /dev/null || return 0
  echo "FAILED: a password, session or key is in the logs"; return 1
}

run_e2e() {
  # Only Caddy may be reachable from outside.
  docker compose --env-file e2e/test.env -f compose.yaml --profile cloudflare config --format json |
    docker run --rm -i node:24-slim node -e '
      const { services } = JSON.parse(require("fs").readFileSync(0));
      const open = Object.keys(services).filter((name) => services[name].ports?.length);
      if (open.join() !== "caddy") { console.log("FAILED: these publish ports:", open); process.exit(1); }
      // "make up" replaces a container when its image changes, but not when a file mounted into it does.
      const mounted = Object.keys(services).filter((name) => services[name].volumes?.some((v) => v.type === "bind"));
      // A page being watched could reach whatever shares a network with the browser.
      const near = Object.keys(services).filter((name) => "pages" in (services[name].networks ?? {}) && !["browser", "checker"].includes(name));
      const helpers = Object.keys(services).filter((name) => "solver" in (services[name].networks ?? {}));
      if (helpers.sort().join() !== "checker,flaresolverr" || Object.keys(services.flaresolverr.networks).join() !== "solver") { console.log("FAILED: within reach of FlareSolverr:", helpers); process.exit(1); }
      const askers = Object.keys(services).filter((name) => "ai" in (services[name].networks ?? {}));
      if (askers.sort().join() !== "ai,checker" || Object.keys(services.ai.networks).join() !== "ai") { console.log("FAILED: within reach of the AI container:", askers); process.exit(1); }
      if (services.ai.environment || services.ai.volumes || !services.ai.read_only) { console.log("FAILED: the AI container has something it should not have"); process.exit(1); }
      const fetchers = Object.keys(services).filter((name) => "fetch" in (services[name].networks ?? {}));
      if (fetchers.sort().join() !== "checker,fetcher" || Object.keys(services.fetcher.networks).sort().join() !== "fetch,play") { console.log("FAILED: within reach of the fetcher:", fetchers); process.exit(1); }
      const players = Object.keys(services).filter((name) => "play" in (services[name].networks ?? {}));
      if (players.sort().join() !== "api,fetcher") { console.log("FAILED: on the network for playing:", players); process.exit(1); }
      if (services.fetcher.environment || services.fetcher.volumes || !services.fetcher.read_only) { console.log("FAILED: the fetcher has something it should not have"); process.exit(1); }
      const refused = process.argv[1].match(/[a-z]+/g).sort().join();
      if (refused !== Object.keys(services).sort().join()) { console.log("FAILED: OWN_NAMES in fetcher/server.py are not the services:", refused); process.exit(1); }
      if (near.length || Object.keys(services.browser.networks).join() !== "pages") { console.log("FAILED: within reach of the browser:", near); process.exit(1); }
      if (mounted.length) { console.log("FAILED: updates would not reach files mounted into:", mounted); process.exit(1); }' "$(sed -n 's/^OWN_NAMES = //p' fetcher/server.py)" || return 1
  e2e_tests e2e account &&
    setup_code_is_easy_to_find "${E2E[@]}" &&
    logs_have_no_secrets e2e &&
    group e2e "${E2E[@]}" stop api &&
    group e2e "${E2E[@]}" run --rm -T --no-deps -e GROUP=api-down e2e
}

clean_up() {
  take_down "$1"
  # When there's no room for a network, Compose gives up while it's still making others.
  [ -z "$(docker network ls -q --filter "label=com.docker.compose.project=megoo-test-$1")" ] || { sleep 3; take_down "$1"; }
}

take_down() {
  case $1 in
    e2e*) group "$1" "${E2E[@]}" --profile test --profile cloudflare down -v ;;
    setup | backup) ;;
    *) group "$1" -f compose.test.yaml down -v ;;
  esac
}

groups=("$@"); [ $# -gt 0 ] || groups=(backend solver pages checks frontend testsite ai fetcher setup backup e2e e2e_watching e2e_ready e2e_pictures e2e_watches e2e_changes e2e_alerts e2e_ai e2e_api e2e_screens e2e_logins e2e_cloudflare)
logs=$(mktemp -d)
# Each e2e group needs seven networks, and Docker has room for about 30 in all. So two at a time.
mkfifo "$logs/.slots"; exec 9<> "$logs/.slots"; printf 'xx' >&9
one_group() {
  case $1 in e2e* | backup) read -r -n 1 -u 9 ;; esac
  local result tries
  for tries in {1..60}; do
    "run_$1"; result=$?
    clean_up "$1" > /dev/null 2>&1
    # Other groups, or something else on this computer, have the networks. They give them back.
    [ $result != 0 ] && grep "address pools have been fully subnetted" "$logs/$1" > /dev/null || break
    : > "$logs/$1"
    sleep 15
  done
  case $1 in e2e* | backup) printf 'x' >&9 ;; esac
  return $result
}
pids=()
for name in "${groups[@]}"; do
  one_group "$name" >> "$logs/$name" 2>&1 &  # >>, because it can start over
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
