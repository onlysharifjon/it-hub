#!/usr/bin/env bash
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo 'Docker deployment requires administrator access.' >&2; exit 1; }
release=/var/www/it-hub/patches/space-brand-rocket
backup=/var/www/it-hub/data/backups/releases/20261109-brand-rocket
tag=$(cat "$release/SOURCE_REVISION")
[[ $tag =~ ^[0-9a-f]{7,40}$ ]]
test -f "$release/qa/passed"
cd /var/www/minar-stack
grep -qx 'SPACE_WEB_TAG=6a2d7ca' .env
test ! -e "$backup/activated"

docker build --pull=false --network=none -t "minar/space-web:$tag" "$release/runtime"
install -d -m 700 "$backup"
umask 077
cp .env "$backup/stack.env"
docker compose ps -q crm-api space-api worker postgres redis > "$backup/services-before.txt"

set_tag() {
  python3 - "$1" <<'PY'
from pathlib import Path
import os, sys
p=Path('.env'); original=p.stat(); lines=p.read_text().splitlines()
assert sum(line.startswith('SPACE_WEB_TAG=') for line in lines)==1
target=p.with_name('.env.brand-rocket-tmp')
with target.open('w') as f:
    f.write('\n'.join('SPACE_WEB_TAG='+sys.argv[1] if line.startswith('SPACE_WEB_TAG=') else line for line in lines)+'\n')
    f.flush(); os.fsync(f.fileno())
target.chmod(original.st_mode & 0o777)
os.chown(target, original.st_uid, original.st_gid)
target.replace(p)
PY
}
rollback() {
  code=$?
  trap - ERR
  echo 'Verification failed; restoring previous Space frontend.' >&2
  set_tag 6a2d7ca
  docker compose up -d --no-deps --no-build --pull never --wait --wait-timeout 120 space-web
  exit "$code"
}
# Recheck after the build so another deployment cannot be silently overwritten.
grep -qx 'SPACE_WEB_TAG=6a2d7ca' .env
trap rollback ERR
set_tag "$tag"
docker compose up -d --no-deps --no-build --pull never --wait --wait-timeout 120 space-web
docker compose ps -q crm-api space-api worker postgres redis > "$backup/services-after.txt"
cmp "$backup/services-before.txt" "$backup/services-after.txt"
curl -fsS --max-time 20 http://127.0.0.1:3000/ -o "$backup/home.html"
curl -fsS --max-time 20 http://127.0.0.1:3000/images/cosmic/rocket-flight.webp -o "$backup/rocket.webp"
cmp "$release/runtime/dist/client/images/cosmic/rocket-flight.webp" "$backup/rocket.webp"
curl -fsS --max-time 20 http://127.0.0.1:3000/brand/minar-logo.svg -o "$backup/logo.svg"
curl -fsS --max-time 20 https://space.minaracademy.uz/images/cosmic/rocket-flight.webp -o "$backup/public-rocket.webp"
cmp "$backup/rocket.webp" "$backup/public-rocket.webp"
curl -fsS --max-time 20 http://127.0.0.1:8002/healthz
date -u +%FT%TZ > "$backup/activated"
trap - ERR
echo "Space frontend activated: $tag"
docker compose ps space-web --format 'table {{.Service}}\t{{.Image}}\t{{.Status}}'
