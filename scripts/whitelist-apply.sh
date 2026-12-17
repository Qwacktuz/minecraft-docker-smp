#!/usr/bin/env bash
# Applies whitelist.json from WEB_BUCKET to the running game without a restart:
# `whitelist add` / `whitelist remove` over RCON for each difference with the
# game's own whitelist (scripts/whitelist.py changes). Runs on the VPS from
# ~/app; `bin/server whitelist apply` calls it, and the Discord bot and /admin
# start that through the Server workflow (action=whitelist).
#
# It also writes the list into .env's MC_WHITELIST, so the next `docker compose
# up` agrees. A restart of the same container (e.g. after a crash) still uses
# the list from the last deploy until the next start or redeploy.
set -euo pipefail

APP_DIR="${APP_DIR:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)}"
cd "$APP_DIR"
# shellcheck source=lib.sh
. "$(dirname -- "${BASH_SOURCE[0]}")/lib.sh"
SCRIPT_DIR=$(dirname -- "${BASH_SOURCE[0]}")

die() { echo "whitelist-apply: $*" >&2; exit 1; }

# shellcheck disable=SC1091
web_bucket=$(set -a; . ./.env; echo "${WEB_BUCKET:-}")
[[ -n "$web_bucket" ]] || die "WEB_BUCKET is not set"
docker compose ps --status running --services 2>/dev/null | grep -qx minecraft-service ||
  die "the game isn't running; the list applies at the next start"

wanted=$(r2_rclone "$(id -u):$(id -g)" - cat "r2:$web_bucket/whitelist.json") ||
  die "could not read whitelist.json from $web_bucket"
names=$(python3 "$SCRIPT_DIR/whitelist.py" csv <<< "$wanted") || die "whitelist.json is not valid"
changes=$(python3 "$SCRIPT_DIR/whitelist.py" changes data/minecraft/whitelist.json <<< "$wanted") ||
  die "could not compare with the game's whitelist"

count=0
while read -r change name; do
  [[ -n "$change" ]] || continue
  docker compose exec -T minecraft-service rcon-cli "whitelist $change $name"
  count=$((count + 1))
done <<< "$changes"

grep -v '^MC_WHITELIST=' .env > .env.new || true
echo "MC_WHITELIST=$names" >> .env.new
chmod 600 .env.new
mv -f -- .env.new .env
echo "Whitelist applied: $count change(s)."
