#!/bin/sh
set -e

SECRETS_DIR="/data/secrets"
MIRRORBLADE_CONFIG="/etc/mirrorblade/mirrorblade.toml"
GOBLIN_DIR="/usr/local/bin/goblin"
SERVER_PORT=${PORT:-8080}

mkdir -p "$SECRETS_DIR" "/etc/mirrorblade"

if command -v ipfs >/dev/null 2>&1; then
  ipfs init 2>/dev/null || true
  ipfs config Addresses.Gateway /ip4/0.0.0.0/tcp/8081
  ipfs config Addresses.API /ip4/127.0.0.1/tcp/5001
  ipfs daemon --migrate=true > /tmp/ipfs.log 2>&1 &
  sleep 3
fi

if [ ! -f "$MIRRORBLADE_CONFIG" ] && [ -f "/app/default_mirrorblade.toml" ]; then
  cp /app/default_mirrorblade.toml "$MIRRORBLADE_CONFIG"
fi

GOBLIN_PATH=$(find "$GOBLIN_DIR" -name "goblin_mirrorblade" -type f -executable 2>/dev/null | head -n 1)
if [ -n "$GOBLIN_PATH" ]; then
  echo "Found goblin at $GOBLIN_PATH"
  export GOBLIN_PATH
  chmod +x "$GOBLIN_PATH"
  export EXPECTED_GOBLIN_HASH=${EXPECTED_GOBLIN_HASH:-$(sha256sum "$GOBLIN_PATH" | awk '{print $1}')}
else
  echo "WARN: goblin binary not found - continuing without it"
fi

[ -z "$OLIVIA_AI_KEY" ] && export OLIVIA_AI_KEY=$(openssl rand -hex 32)
[ -z "$XEM_PRIVATE_KEY" ] && export XEM_PRIVATE_KEY=$(openssl rand -hex 32)
[ -z "$XEM_PUBLIC_KEY" ] && export XEM_PUBLIC_KEY=$(echo "$XEM_PRIVATE_KEY" | sha256sum | awk '{print $1}')
[ -z "$DATABASE_URL" ] && export DATABASE_URL="postgres://user:password@localhost:5432/dbname"

echo "Starting server.py on $SERVER_PORT..."
if [ -f "/app/server.py" ]; then
  exec uvicorn server:app --host 0.0.0.0 --port $SERVER_PORT
else
  exec python -m uvicorn server:app --host 0.0.0.0 --port 8080
fi
