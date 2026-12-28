#!/usr/bin/env bash
# Run only on the isolated demo host, from a trusted repository checkout.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
name=doctorai-cloud-demo
volume=doctorai-cloud-demo-data
image=doctorai:cloud-demo

if docker container inspect "$name" >/dev/null 2>&1; then
  echo "Container already exists. Use docker start $name or follow the upgrade guide." >&2
  exit 1
fi

docker build --tag "$image" .
docker volume create "$volume" >/dev/null
docker run --detach --name "$name" --restart unless-stopped \
  --publish 127.0.0.1:8000:8000 \
  --read-only --tmpfs /tmp:rw,nosuid,nodev --security-opt no-new-privileges \
  --cap-drop ALL --init --pids-limit 256 \
  --memory 1400m --cpus 1.5 --log-driver local --log-opt max-size=10m --log-opt max-file=3 \
  --mount "type=volume,source=$volume,target=/app/data" \
  --env DOCTORAI_DB_PATH=/app/data/doctorai.db \
  --env DOCTORAI_MODEL_MODE=demo --env DOCTORAI_WORKFLOW_ENGINE=langgraph \
  --env DOCTORAI_ENABLE_BENCHMARK=0 --env GEMINI_API_KEY= --env OPENAI_API_KEY= \
  "$image"

for ((i=0; i<60; i++)); do
  if [[ "$(docker inspect -f '{{.State.Health.Status}}' "$name")" == healthy ]]; then
    echo 'Synthetic demo is healthy on host loopback port 8000.'
    exit 0
  fi
  sleep 3
done
echo 'Demo did not become healthy. Inspect docker logs doctorai-cloud-demo.' >&2
exit 1
