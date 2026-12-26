#!/usr/bin/env bash
# Runs the test groups side by side. Each group gets its own containers, because
# tests reset the test site. The containers stay up between runs: "test.sh down" stops them.
#   test.sh                 every group
#   test.sh viewer viewer2  only these
set -uo pipefail
cd "$(dirname "$0")"

# file:which tests
saves="works_in_a_new_browser"
clearance="cookie or clearance_moves or work_together or unreachable"
flows="sign_in or dropdown or saving or popup or left_alone"
declare -A groups=(
  [sessions]="test_sessions.py:$saves"
  [expiry]="test_sessions.py:not ($saves)"
  [viewer]="test_viewer.py:$flows"
  [viewer2]="test_viewer.py:not ($flows)"
  [flaresolverr]="test_flaresolverr.py:$clearance"
  [flaresolverr2]="test_flaresolverr.py:not ($clearance)"
)
compose() { docker compose --progress quiet -p "megoo-m1-$1" "${@:2}"; }

if [ "${1:-}" = down ]; then
  for g in "${!groups[@]}"; do compose "$g" --profile run down -v & done
  wait; exit
fi

names=("$@"); [ $# -gt 0 ] || names=(sessions expiry viewer viewer2 flaresolverr flaresolverr2)
docker compose --progress quiet build testsite spike || exit 1
logs=$(mktemp -d)
pids=()
for g in "${names[@]}"; do
  (
    IFS=: read -r file which <<< "${groups[$g]}"
    compose "$g" up -d --wait testsite browser flaresolverr &&
      compose "$g" run --rm -T --no-deps spike pytest -q "tests/$file" -k "$which" &&
      if compose "$g" logs flaresolverr | grep -qE "'?(sid|cf_clearance)'?"; then
        echo "FAILED: FlareSolverr wrote cookies to its log"; exit 1
      fi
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
