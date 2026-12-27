#!/usr/bin/env bash
# Saves the database and the pictures to one file in backups/, while the app goes on.
#   scripts/backup.sh [the start of the file's name]        BACKUPS is another folder
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077  # it contains the texts and pictures of private pages

compose() { docker compose --progress quiet "$@"; }
run() { compose run --rm -T --no-deps "$@"; }

backups=${BACKUPS:-backups}
mkdir -p "$backups"
chmod 700 "$backups"  # also if something else has made it
name="$backups/${1:-megoo}-$(date +%Y-%m-%d-%H%M%S).tar"
work=$(mktemp -d)
started=""
clean_up() {
  rm -rf "$work" "$name.part"
  [ -z "$started" ] || compose stop db
}
trap clean_up EXIT
trap 'exit 130' INT TERM HUP

if [ -z "$(compose ps --status running -q db)" ]; then
  started=yes
  compose up -d --wait db
fi

run api python -m app.cli about > "$work/about.json"
# First the database, then the pictures: so every picture that the database knows is there.
compose exec -T db pg_dump -U megoo -Fc megoo > "$work/database.dump"
# In the container, because only there are the pictures. about.json comes first, so that it's found quickly.
# Checks go on meanwhile, and each replaces a picture. tar notices that and ends with 1, which is all right.
tar -C "$work" -cf - about.json database.dump | run api sh -c '
  set -e
  cd "$(mktemp -d)" && tar -xf -
  tar --warning=no-file-changed --warning=no-file-removed --transform "s,^\.\(/\|\$\),pictures\1," \
    --owner 0 --group 0 -cf - about.json database.dump -C /data/pictures . || [ $? = 1 ]
' > "$name.part"
tar -tf "$name.part" database.dump > /dev/null  # it can be read
mv "$name.part" "$name"

echo "Saved to $name ($(du -h "$name" | cut -f1))."
echo "It holds the texts and pictures of your pages, also of private ones, so keep it where only you can read it."
echo "Keep ENCRYPTION_KEY from .env somewhere else, too. Without it, you'd have to sign in to your logins again,"
echo "and to enter the keys of AI models and the Telegram token again."
