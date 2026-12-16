#!/usr/bin/env bash
set -euo pipefail
printf 'cpu='; nproc
awk '/^MemTotal:/{print}' /proc/meminfo
df -B1 --output=avail .
test "$(docker info --format '{{.CgroupVersion}}')" = 2
if ! docker image inspect python:3.12-slim >/dev/null 2>&1; then
  timeout 90s docker pull --quiet python:3.12-slim
fi
# L'immagine in esecuzione è fissata all'identità risolta, senza download nel workload.
image=$(docker image inspect --format '{{.Id}}' python:3.12-slim)
printf 'image=%s\n' "$image"
docker image inspect --format '{{json .RepoDigests}}' "$image"
name="synthetic-ci-$BASHPID"
trap 'docker rm -f "$name" >/dev/null 2>&1 || true' EXIT
timeout 35s docker run --pull=never --name "$name" --rm --init --network none \
  --ipc none --cgroupns private --memory 128m --memory-swap 128m --cpus 1 --pids-limit 16 \
  --read-only --cap-drop ALL --security-opt no-new-privileges --user 65534:65534 \
  --tmpfs /scratch:rw,noexec,nosuid,nodev,size=4m,mode=1777 \
  --mount "type=bind,source=$PWD/synthetic.py,target=/synthetic.py,readonly" \
  "$image" /usr/bin/env -i PATH=/usr/local/bin:/usr/bin:/bin python3 -IB /synthetic.py
