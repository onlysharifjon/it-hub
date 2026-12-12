#!/usr/bin/env bash
set -euo pipefail

mode=${1:---check}
[[ $mode == --check || $mode == --apply ]]
[[ $EUID -eq 0 ]] || { echo 'Docker requires administrator access.' >&2; exit 1; }

# Keep current releases and the immediate previous deployed version of each app.
# Disabled bot service retains the image configured by the current API release.
protected=(
  minar/space-web:1726c6d minar/space-web:6a2d7ca
  minar/ithub-api:e7de509 minar/ithub-api:c8375f3
  minar/crm-web:e7de509 minar/crm-web:aead9d2
  minar/ithub-bot:e7de509
)
candidates=(
  minar/space-web:4c1924c minar/space-web:04ab1f3
  minar/space-web:040cfe2 minar/space-web:2b763a9
  minar/space-web:dc24828 minar/space-web:999d4ca
  minar/space-web:a16e434 minar/space-web:37a067d
  minar/space-web:80f3089 minar/space-web:a3f6d4e
  minar/ithub-api:901ebb5 minar/ithub-api:aead9d2 minar/ithub-api:31003d9
  minar/crm-web:31003d9 minar/crm-web:2dd4089
  minar/ithub-bot:8b3ec47 minar/ithub-bot:50aac1a minar/ithub-bot:eba3391
)

configured_images() {
  # Print only image references, never environment secrets.
  python3 - <<'PY'
from pathlib import Path
names={'ITHUB_TAG':('minar/ithub-api','minar/ithub-bot'),
       'CRM_WEB_TAG':('minar/crm-web',),'SPACE_WEB_TAG':('minar/space-web',)}
for line in Path('/var/www/minar-stack/.env').read_text().splitlines():
    key,sep,value=line.partition('=')
    if sep and key in names:
        for name in names[key]: print(name+':'+value.strip())
PY
}

echo "Candidate old images: ${#candidates[@]}"
printf '%s\n' "${candidates[@]}"
echo 'Retain current/previous releases, all container-referenced images, volumes, and bind-mounted files.'
echo 'Remove only the successfully exited minar-migrate-1 container, without its volumes.'
echo 'Clear unused build cache; running builds retain their active cache.'
[[ $mode == --apply ]] || exit 0

cleanup_root=/var/www/it-hub/patches/docker-cleanup
cleanup_run=$(mktemp -d "$cleanup_root/run.XXXXXX")
chmod 755 "$cleanup_run"
docker system df > "$cleanup_run/docker-before.txt"
df -B1 / > "$cleanup_run/disk-before.txt"
docker ps --no-trunc --format '{{.ID}} {{.Names}}' | sort > "$cleanup_run/running-before.txt"
docker volume ls -q | sort > "$cleanup_run/volumes-before.txt"
configured_images | sort > "$cleanup_run/configured-before.txt"

if docker container inspect minar-migrate-1 >/dev/null 2>&1; then
  migration_state=$(docker inspect --format '{{.State.Status}} {{.State.ExitCode}}' minar-migrate-1)
  if [[ $migration_state == 'exited 0' ]]; then
    docker container rm minar-migrate-1 > "$cleanup_run/container-removal.txt"
    echo 'Removed completed migration container.'
  else
    echo "Preserved migration container: $migration_state"
  fi
fi

removed=0
skipped=0
for ref in "${candidates[@]}"; do
  if ! docker image inspect "$ref" >/dev/null 2>&1; then continue; fi
  # Re-read live references before each removal, protecting concurrent rollbacks.
  live_image_id=$(docker image inspect --format '{{.Id}}' "$ref")
  mapfile -t container_ids < <(docker ps -aq)
  if [[ ${#container_ids[@]} -gt 0 ]] && docker container inspect --format '{{.Image}}' "${container_ids[@]}" | grep -Fxq "$live_image_id"; then
    echo "Preserved container-referenced image: $ref"
    skipped=$((skipped+1)); continue
  fi
  if { printf '%s\n' "${protected[@]}"; configured_images; } | grep -Fxq "$ref"; then
    echo "Preserved configured image: $ref"
    skipped=$((skipped+1)); continue
  fi
  if docker image rm "$ref" >> "$cleanup_run/image-removal.txt" 2>&1; then
    removed=$((removed+1))
    echo "Removed old image reference: $ref"
  else
    skipped=$((skipped+1))
    echo "Preserved image with remaining dependencies: $ref"
  fi
done

docker builder prune --all --force > "$cleanup_run/cache-removal.txt" 2>&1
docker system df > "$cleanup_run/docker-after.txt"
df -B1 / > "$cleanup_run/disk-after.txt"
docker ps --no-trunc --format '{{.ID}} {{.Names}}' | sort > "$cleanup_run/running-after.txt"
docker volume ls -q | sort > "$cleanup_run/volumes-after.txt"
configured_images | sort > "$cleanup_run/configured-after.txt"
cmp "$cleanup_run/running-before.txt" "$cleanup_run/running-after.txt"
cmp "$cleanup_run/volumes-before.txt" "$cleanup_run/volumes-after.txt"
cmp "$cleanup_run/configured-before.txt" "$cleanup_run/configured-after.txt"
for ref in "${protected[@]}"; do docker image inspect "$ref" >/dev/null; done
curl -fsS --max-time 15 http://127.0.0.1:3000/ -o /dev/null
curl -fsS --max-time 15 http://127.0.0.1:8080/ -o /dev/null
curl -fsS --max-time 15 http://127.0.0.1:8002/healthz
echo
echo "Removed image references: $removed; preserved candidates: $skipped"
echo "Audit: $cleanup_run"
cat "$cleanup_run/docker-after.txt"
df -h /
docker ps --format 'table {{.Names}}\t{{.Status}}'
