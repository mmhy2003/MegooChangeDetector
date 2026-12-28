#!/usr/bin/env bash
# Tests backup.sh and restore.sh with an installation of its own. Without the frontend and the browser.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
export BACKUPS="$work/backups" COMPOSE_FILE=compose.yaml COMPOSE_PROJECT_NAME=megoo-test-backup
export COMPOSE_ENV_FILES="$work/env"
trap 'docker compose --progress quiet down -v > /dev/null 2>&1; rm -rf "$work"' EXIT

fail() { echo "FAILED: $1"; [ ! -e "$work/out" ] || tail -n 20 "$work/out"; exit 1; }
is() { [ "$2" = "$3" ] || fail "$1: expected “$3”, got “$2”"; }
says() { grep -F "$1" "$work/out" > /dev/null || fail "it doesn't say “$1”"; }
key() { sed "s/^ENCRYPTION_KEY=.*/ENCRYPTION_KEY=only-for-tests-$1-0123456789-0123456789/" e2e/test.env > "$work/env"; }
in_app() { docker compose --progress quiet run --rm -T --no-deps checker python - "$@" < scripts/test-backup.py; }
look() { in_app look; }
query() { docker compose exec -T db psql -qAt -U megoo megoo -c "$1"; }
runs() { docker compose ps --status running --services | sort | xargs; }
restore() { yes=1 scripts/restore.sh "$@" > "$work/out" 2>&1; }
part() { python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin)[sys.argv[1]]))' "$1"; }
step() { echo "- $1"; }

key mine
# The helper runs in the checker, whose image could be one of an earlier run.
{ docker compose --progress quiet build checker && docker compose --progress quiet up -d --build --wait api; } > "$work/out" 2>&1 || fail "it doesn't start"
in_app fill 20000

step "a backup, while the app runs"
before=$(look)
scripts/backup.sh > "$work/out" 2>&1 || fail "no backup"
backup=$(ls "$BACKUPS"/megoo-*.tar)
says "Saved to $backup"
says "Keep ENCRYPTION_KEY"
is "files" "$(tar -tf "$backup" | grep -vc '^pictures/.')" 3
is "who can read it" "$(stat -c %a "$BACKUPS" "$backup" | xargs)" "700 600"
is "running" "$(runs)" "api db"
for secret in $(sed -n 's/^[A-Z_]*\(KEY\|PASSWORD\)=//p' "$work/env") SECRET- "correct horse"; do
  ! grep -aF -e "$secret" "$backup" "$work/out" > /dev/null || fail "a secret is in the backup or the output"
  ! tar -xOf "$backup" database.dump | docker compose exec -T db pg_restore -f - | grep -F -e "$secret" > /dev/null || fail "a secret is in the dump"
done

step "a backup, while pictures come and go"
docker compose run --rm -T --no-deps checker sh -c '
  cd /data/pictures && for i in $(seq 1 20000); do echo x > other-$i; done
  for i in $(seq 1 60); do rm -f other-$i; echo y > new-$i; echo longer >> other-19999; sleep 0.2; done; rm -f other-* new-*' &
coming=$!
sleep 4
for _ in 1 2 3; do scripts/backup.sh busy > "$work/out" 2>&1 || fail "no backup while pictures come and go"; done
wait $coming
chmod 755 "$BACKUPS"; scripts/backup.sh busy > "$work/out" 2>&1
is "who can read the folder afterwards" "$(stat -c %a "$BACKUPS")" 700

step "changes afterwards, and restore"
query "UPDATE watch SET name = 'changed'; DELETE FROM change"
docker compose run --rm -T --no-deps checker sh -c 'rm /data/pictures/*.jpg'
restore "$backup" || fail "no restore"
says "Restored. Sign in again"
! grep -q "enter the keys of AI models" "$work/out" || fail "it talks about another key"
after=$(look)
for what in secrets pictures watch box revision; do is "$what" "$(part $what <<< "$after")" "$(part $what <<< "$before")"; done
is "all rows but the sign-in" "$(part counts <<< "$after")" "$(part counts <<< "$before" | sed 's/, "sign_in": 1//')"
is "jobs that nobody has" "$(part jobs_free <<< "$after")" true
is "running" "$(runs)" "api db"
is "a backup of what was there" "$(ls "$BACKUPS" | grep -c '^before-restore-')" 1
is "databases" "$(query 'SELECT string_agg(datname, $$ $$ ORDER BY datname) FROM pg_database')" "megoo postgres template0 template1"

step "files that can't be restored change nothing"
query "UPDATE watch SET name = 'mine'"
unchanged() { is "the data" "$(query 'SELECT name FROM watch')" mine; is "running" "$(runs)" "api db"; }
mkdir "$work/x"; tar -C "$work/x" -xf "$backup"
refused() { restore "$1" && fail "it accepts $1"; says "$2"; unchanged; }
head -c 100000 "$backup" > "$work/cut.tar"; refused "$work/cut.tar" "damaged"
echo hello > "$work/text.tar"; refused "$work/text.tar" "This isn't a backup of Change Detector"
refused "$work/nothing.tar" "There's no file"
refused "" "Which one?"
tar -C "$work/x" --transform 's,^about,../about,' -P -cf "$work/dots.tar" about.json database.dump; refused "$work/dots.tar" "This isn't a backup"
ln -s /etc/passwd "$work/x/link"; tar -C "$work/x" --transform 's,^link,pictures/00000000-0000-0000-0000-000000000000.jpg,' -cf "$work/link.tar" about.json database.dump link; refused "$work/link.tar" "This isn't a backup"
mkdir "$work/x/many"; for i in $(seq 1 9999); do echo x > "$work/x/many/00000000-0000-0000-0000-00000000$(printf %04d "$i").jpg"; done
tar -C "$work/x" --transform 's,^link,pictures/00000000-0000-0000-0000-000000000000.jpg,;s,^many,pictures,' -cf "$work/links.tar" about.json database.dump link many; refused "$work/links.tar" "This isn't a backup"
again() { tar -C "$work/x" -cf "$1" about.json database.dump pictures; }
sed -i.bak 's/"revision": "[^"]*"/"revision": "ffffffffffff"/' "$work/x/about.json"; again "$work/newer.tar"; refused "$work/newer.tar" "newer version"
mv "$work/x/about.json.bak" "$work/x/about.json"
mv "$work/x/database.dump" "$work/dump"; head -c 500000 "$work/dump" > "$work/x/database.dump"; again "$work/half.tar"; refused "$work/half.tar" "The backup is damaged. Nothing was changed."
mv "$work/dump" "$work/x/database.dump"
echo no | scripts/restore.sh "$backup" > "$work/out" 2>&1 && fail "it doesn't ask"; says "Nothing was changed."; unchanged

step "stopped on the way"
mkdir "$work/bin"
for at in pg_restore "tar -C /data/pictures" "ALTER DATABASE"; do
  # A docker that sends restore.sh what Ctrl+C sends, when it's asked for this.
  cat > "$work/bin/docker" <<EOF
#!/usr/bin/env bash
case "\$*" in *"$at"*) kill -TERM "\$(cat "$work/pid")" ;; esac
exec $(command -v docker) "\$@"
EOF
  chmod +x "$work/bin/docker"
  yes=1 PATH="$work/bin:$PATH" scripts/restore.sh "$backup" > "$work/out" 2>&1 &
  echo $! > "$work/pid"
  if wait $!; then
    [ "$at" = "ALTER DATABASE" ] || fail "it goes on after being stopped at $at"  # from there on, it has to finish
    is "the data" "$(query 'SELECT name FROM watch')" "Order مرحبا"
  else
    says "Nothing was changed."; unchanged
  fi
  is "databases" "$(query 'SELECT count(*) FROM pg_database')" 4
done

step "the picture of the current data, when a restore of the same ones is cut off"
cat > "$work/bin/docker" <<EOF
#!/usr/bin/env bash
case "\$*" in *"tar -C /data/pictures"*) head -c 3000 | $(command -v docker) "\$@" ;; *) exec $(command -v docker) "\$@" ;; esac
EOF
PATH="$work/bin:$PATH" restore "$backup" && fail "it goes on without all pictures"
says "Nothing was changed."
is "pictures" "$(part pictures <<< "$(look)")" "$(part pictures <<< "$before")"

step "when Ctrl+C reaches docker itself at the swap"
for real in no yes; do
  query "UPDATE watch SET name = 'mine'"
  cat > "$work/bin/docker" <<EOF
#!/usr/bin/env bash
case "\$*" in *"ALTER DATABASE"*) [ $real = no ] || $(command -v docker) "\$@"; exit 130 ;; esac
exec $(command -v docker) "\$@"
EOF
  if PATH="$work/bin:$PATH" restore "$backup"; then
    says "Restored."; is "the data" "$real $(query 'SELECT name FROM watch')" "yes Order مرحبا"
  else
    says "Nothing was changed."; is "the data" "$real $(query 'SELECT name FROM watch')" "no mine"
  fi
  is "databases" "$(query 'SELECT count(*) FROM pg_database')" 4
done

step "without the internet"
cat > "$work/bin/docker" <<EOF
#!/usr/bin/env bash
case "\$*" in *" build "*) echo "failed to resolve source metadata"; exit 1 ;; esac
exec $(command -v docker) "\$@"
EOF
PATH="$work/bin:$PATH" restore "$backup" || fail "no restore without the internet"
says "Restored."

step "an older backup is brought up to date"
docker compose run --rm -T --no-deps api alembic downgrade 92771ec5e61b > "$work/out" 2>&1 || fail "no downgrade"
scripts/backup.sh older > "$work/out" 2>&1 || fail "no backup of an older version"
restore "$BACKUPS"/older-*.tar || fail "no restore of an older version"
is "revision" "$(part revision <<< "$(look)")" "$(part revision <<< "$before")"
is "watch" "$(query 'SELECT name FROM watch')" "Order مرحبا"

step "a new, empty installation with another key"
docker compose --progress quiet down -v > /dev/null 2>&1
key another
restore "$backup" || fail "no restore on a new installation"
says "another ENCRYPTION_KEY"
says "enter the keys of AI models"
says "make up"
is "running" "$(runs)" ""
docker compose --progress quiet up -d --wait api > "$work/out" 2>&1 || fail "it doesn't start afterwards"
is "secrets" "$(part secrets <<< "$(look)")" '["locked", "locked", "locked"]'

step "the same with the right key, and while the app is off"
docker compose --progress quiet down -v > /dev/null 2>&1
key mine
restore "$backup" || fail "no restore on a new installation"
scripts/backup.sh again > "$work/out" 2>&1 || fail "no backup while the app is off"
is "running" "$(runs)" ""
docker compose --progress quiet up -d --wait api > "$work/out" 2>&1 || fail "it doesn't start afterwards"
is "secrets" "$(part secrets <<< "$(look)")" "$(part secrets <<< "$before")"
is "half files" "$(find "$BACKUPS" -name '*.part' | wc -l)" 0
echo "backup.sh and restore.sh: all checks passed"
