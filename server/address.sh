#!/bin/bash
# Move OpenReader to a new address and give the queue access again.
# usage: address.sh https://host:3443 https://host:3444     (page, audio)
set -eu
cd "$(dirname "$0")"
systemctl --user stop audiobooks-queue
sed -i "s#^BASE_URL=.*#BASE_URL=$1#; s#^COMPUTE_WORKER_PUBLIC_URL=.*#COMPUTE_WORKER_PUBLIC_URL=$2#" .env
docker compose up -d 2>&1 | tail -1
for _ in $(seq 60); do curl -fs -m 5 -o /dev/null "$1/api/auth/ok" && break; sleep 1; done
rm -f ../reader.json
../.venv/bin/python connect.py
systemctl --user start audiobooks-queue
