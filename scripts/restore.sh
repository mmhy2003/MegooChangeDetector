#!/usr/bin/env bash
# Replaces the database and the pictures with those of a backup. Until the very end, the current data stays as it is.
#   scripts/restore.sh backups/megoo-….tar        `yes=1` in the environment answers the question
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077

compose() { docker compose --progress quiet "$@"; }
run() { compose run --rm -T --no-deps "$@"; }
sql() { compose exec -T db psql -v ON_ERROR_STOP=1 -qAt -U megoo -d postgres "$@"; }
fail() { echo "$1"; exit 1; }

file=${1:-}
[ -n "$file" ] || fail "Which one? For example: make restore file=$(ls -t backups/*.tar 2> /dev/null | head -n 1 || true)"
[ -r "$file" ] || fail "There's no file $file."
[ -e .env ] || [ -n "${COMPOSE_ENV_FILES:-}" ] || fail "There's no .env yet. Run: make setup"

# What's in it, before anything of it is used
names='^(about\.json|database\.dump|pictures/([0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}\.jpg)?)$'
found=$(tar -tf "$file" 2> /dev/null) || fail "This isn't a backup of Change Detector, or it's damaged."
kinds=$(tar -tvf "$file")
if grep -Evq "$names" <<< "$found" || grep -vq '^[-d]' <<< "$kinds"; then
  fail "This isn't a backup of Change Detector."
fi
grep -qx about.json <<< "$found" && grep -qx database.dump <<< "$found" || fail "This isn't a backup of Change Detector."
about=$(tar -xOf "$file" about.json)
# The version that's here now has to know the backup. Building asks the internet for news, even if there's nothing
# to do. Without it, what was built before is good enough: it refuses backups that it doesn't know.
compose build api > /dev/null 2>&1 || echo "The app couldn't be built just now, so the version that was built before is used."
code=0
run api python -m app.cli can-restore <<< "$about" || code=$?
other_key=""
case $code in 0) ;; 4) other_key=yes ;; *) exit 1 ;; esac

value() { sed -n "s/.*\"$1\": \"\{0,1\}\([^\",}]*\).*/\1/p" <<< "$about"; }
echo "The backup is from $(value made_at). Watches: $(value watches). Changes: $(value changes)."
echo "It replaces everything that's in Change Detector now."
if [ "${yes:-}" != 1 ]; then
  read -r -p "Go on? Type yes: " answer || true
  [ "${answer:-}" = yes ] || fail "Nothing was changed."
fi

running=$(compose ps --status running --services)
stopped=""
clean_up() {
  # Whatever happened: what was running runs again, with the data that is there now.
  sql -c "DROP DATABASE IF EXISTS megoo_new WITH (FORCE)" -c "DROP DATABASE IF EXISTS megoo_old WITH (FORCE)" > /dev/null 2>&1 || true
  if [ -n "$stopped" ]; then compose start $stopped || echo "Start the app with: make up"; fi
  grep -qx db <<< "$running" || compose stop db
}
trap clean_up EXIT
trap 'echo "Stopped. Nothing was changed."; exit 130' INT TERM HUP
compose up -d --wait db
# After a power cut in the middle of an earlier restore
sql -c "DROP DATABASE IF EXISTS megoo_new WITH (FORCE)" -c "DROP DATABASE IF EXISTS megoo_old WITH (FORCE)" 2> /dev/null

# From here on, nothing may change what's there, or it wouldn't be in the backup of it.
stopped=$(grep -xE "api|checker" <<< "$running" || true)
[ -z "$stopped" ] || compose stop $stopped

if [ "$(sql -d megoo -c "SELECT to_regclass('account') IS NOT NULL")" = t ] && [ -n "$(sql -d megoo -c 'SELECT 1 FROM account')" ]; then
  echo "First, a backup of what's there now:"
  scripts/backup.sh before-restore | sed -n 1p
fi

echo "Restoring…"
sql -c "CREATE DATABASE megoo_new"
tar -xOf "$file" database.dump |
  compose exec -T db pg_restore -U megoo --single-transaction --exit-on-error --no-owner -d megoo_new ||
  fail "The backup is damaged. Nothing was changed."
run api sh -c 'export DATABASE_URL="${DATABASE_URL%/*}/megoo_new"; alembic upgrade head > /dev/null 2>&1 && python -m app.cli after-restore' ||
  fail "The backup couldn't be brought up to date. Nothing was changed."
# Next to those that are there, which stay as they are. The daily clean-up removes what nobody needs.
run checker tar -C /data/pictures --strip-components 1 --skip-old-files --no-same-permissions -xf - pictures < "$file" ||
  fail "The pictures couldn't be restored. Nothing was changed."

trap '' INT TERM HUP  # only a moment, and not to be stopped halfway
sql -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname IN ('megoo', 'megoo_new')" > /dev/null || true
sql -c "BEGIN" -c "ALTER DATABASE megoo RENAME TO megoo_old" -c "ALTER DATABASE megoo_new RENAME TO megoo" -c "COMMIT" || sleep 2
# Ctrl+C reaches docker all the same, while the database goes on. So only the database knows what has happened.
swapped=""
for _ in 1 2 3 4 5; do
  swapped=$(sql -c "SELECT count(*) FROM pg_database WHERE datname = 'megoo_new'") && break || sleep 1
done
[ "$swapped" = 0 ] || fail "The database was in use. Nothing was changed. Try again."

echo "Restored. Sign in again on each device, with the password from the time of the backup."
if [ -n "$other_key" ]; then
  echo "Because of the other ENCRYPTION_KEY: sign in to your logins again, enter the keys of AI models and the"
  echo "Telegram token again, and turn app alerts on again on each device."
fi
grep -qx caddy <<< "$running" || echo "Start the app with: make up"
