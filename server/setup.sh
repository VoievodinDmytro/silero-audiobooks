#!/bin/bash
# Set up the home server. The repository must be in ~/audiobooks. Safe to run again: passwords and books stay.
set -eu
cd "$(dirname "$(readlink -f "$0")")/.."
[ "$PWD" = "$HOME/audiobooks" ] || { echo "Move this folder to ~/audiobooks first"; exit 1; }
for tool in docker python3 curl openssl; do command -v $tool >/dev/null || { echo "Install $tool first"; exit 1; }; done
docker info >/dev/null 2>&1 || { echo "Docker does not answer. Is it running, are you in the docker group?"; exit 1; }
hash=04cc9b1d08ce38bcaa9d02c488d80d3e6806d17f7eaa7c95982f36a3cbf50b2e
image=$(sed -n 's/^FROM //p' server/Dockerfile)

echo "1/5 Python packages"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/pip install -q torch==2.14.1 --index-url https://download.pytorch.org/whl/cpu
.venv/bin/pip install -q -r requirements.txt

echo "2/5 Silero voice, 148 MB (CC BY-NC 4.0, non-commercial use only)"
mkdir -p model library
if ! echo "$hash  model/v5_6_ru.pt" | sha256sum -c --quiet 2>/dev/null; then
    curl -L --fail --progress-bar --retry 8 --retry-all-errors --retry-delay 5 --speed-limit 5000 --speed-time 40 \
        -o model/v5_6_ru.part https://models.silero.ai/models/tts/ru/v5_6_ru.pt
    echo "$hash  model/v5_6_ru.part" | sha256sum -c --quiet
    mv model/v5_6_ru.part model/v5_6_ru.pt
fi

echo "3/5 OpenReader with word times, a sleep timer and the whole library at once"
docker pull -q "$image"
box=$(docker create "$image")
mkdir -p server/dist.orig
docker cp -q "$box:/opt/openreader/embedded-compute-worker/dist/." server/dist.orig/
mkdir -p server/next.orig
docker cp -q "$box:/app/.next/static" server/next.orig/
docker cp -q "$box:/app/.next/server" server/next.orig/
docker rm "$box" >/dev/null
.venv/bin/python openreader_words.py server/dist.orig server/patched
.venv/bin/python openreader_timer.py server/next.orig server/timer
.venv/bin/python openreader_shelf.py server/next.orig server/shelf
if [ ! -f server/.env ]; then
    (umask 077; cat > server/.env <<EOF
BASE_URL=http://127.0.0.1:3003
COMPUTE_WORKER_PUBLIC_URL=http://127.0.0.1:8081
AUTH_SECRET=$(openssl rand -hex 32)
TTS_PLAYBACK_TOKEN_SECRET=$(openssl rand -hex 32)
BOOTSTRAP_ADMIN_EMAIL=owner@example.com
BOOTSTRAP_ADMIN_PASSWORD=$(openssl rand -hex 12)
EOF
    )
fi
docker compose -f server/compose.yml up -d --build

echo "4/5 Access for the queue"
url=$(sed -n 's/^BASE_URL=//p' server/.env)
for _ in $(seq 90); do curl -fs -m 5 -o /dev/null "$url/api/auth/ok" && break; sleep 1; done
[ -f reader.json ] || .venv/bin/python server/connect.py

echo "5/5 Services"
mkdir -p ~/.config/systemd/user
cp server/*.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now audiobooks-queue
loginctl show-user "$USER" -p Linger | grep -q yes || echo "To keep it working after you log out: sudo loginctl enable-linger $USER"
echo "Done. Put EPUB files into ~/audiobooks/library. Login and password: ~/audiobooks/server/.env"
