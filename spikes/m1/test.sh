#!/usr/bin/env bash
# Runs the test groups side by side. Each group gets its own containers, because
# tests reset the test site. The containers stay up between runs: "test.sh down" stops them.
#   test.sh                 every group
#   test.sh sessions viewer only these
set -uo pipefail
cd "$(dirname "$0")"

declare -A groups=(
  [sessions]="tests/test_sessions.py -k works_in_a_new_browser"
  [expiry]="tests/test_sessions.py -k not(works_in_a_new_browser)"
  [viewer]="tests/test_viewer.py"
  [flaresolverr]="tests/test_flaresolverr.py"
)
compose() { docker compose --progress quiet -p "megoo-m1-$1" "${@:2}"; }

if [ "${1:-}" = down ]; then
  for g in "${!groups[@]}"; do compose "$g" --profile run down -v & done
  wait; exit
fi

names=("$@"); [ $# -gt 0 ] || names=(sessions expiry viewer flaresolverr)
docker compose --progress quiet build testsite spike || exit 1
logs=$(mktemp -d)
pids=()
for g in "${names[@]}"; do
  (
    read -ra args <<< "${groups[$g]}"
    compose "$g" up -d --wait testsite browser flaresolverr &&
      compose "$g" run --rm -T --no-deps spike pytest -q "${args[@]}"
  ) > "$logs/$g" 2>&1 &
  pids+=($!)
done

failed=0
for i in "${!names[@]}"; do
  wait "${pids[$i]}" || failed=1
  echo "== ${names[$i]}"; tail -n "${LINES_SHOWN:-25}" "$logs/${names[$i]}"
done
rm -r "$logs"
exit $failed
