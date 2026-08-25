#!/bin/sh
set -e
export PORT=${PORT:-8080}

SECRETS_DIR="/data/secrets"
MIRRORBLADE_CONFIG="/etc/mirrorblade/mirrorblade.toml"
GOBLIN_DIR="/usr/local/bin/goblin"

mkdir -p "$SECRETS_DIR" "/etc/mirrorblade"

[ -f "/app/default_mirrorblade.toml" ] && [ ! -f "$MIRRORBLADE_CONFIG" ] && cp /app/default_mirrorblade.toml "$MIRRORBLADE_CONFIG"

generate_secret() { openssl rand -hex 32; }

# --- AUTO-INJECT (was lost) ---
[ -z "$OLIVIA_AI_KEY" ] && export OLIVIA_AI_KEY=$(generate_secret) && echo "OLIVIA_AI_KEY: Generated"
[ -z "$SHRINKWRAP_SECRET" ] && export SHRINKWRAP_SECRET=$(generate_secret) && echo "SHRINKWRAP_SECRET: Generated"

if [ -z "$FERNET_KEY" ]; then
  export FERNET_KEY=$(python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" 2>/dev/null || openssl rand -base64 32)
  echo "FERNET_KEY: Generated"
fi

if [ -z "$XEM_PRIVATE_KEY" ]; then
  export XEM_PRIVATE_KEY=$(generate_secret)
  export XEM_PUBLIC_KEY=$(echo "$XEM_PRIVATE_KEY" | sha256sum | awk '{print $1}')
  echo "XEM keys: Generated"
fi

# Goblin hash if binary exists
GOBLIN_PATH=$(find "$GOBLIN_DIR" -name "goblin_mirrorblade" -type f 2>/dev/null | head -n 1)
if [ -n "$GOBLIN_PATH" ]; then
  export GOBLIN_PATH
  [ -z "$EXPECTED_GOBLIN_HASH" ] && export EXPECTED_GOBLIN_HASH=$(sha256sum "$GOBLIN_PATH" | awk '{print $1}') && echo "EXPECTED_GOBLIN_HASH: Generated"
fi

# --- FIX IPFS 8080 conflict ---
if command -v ipfs >/dev/null 2>&1; then
  ipfs init 2>/dev/null || true
  ipfs config Addresses.Gateway /ip4/0.0.0.0/tcp/8081
  ipfs config Addresses.API /ip4/127.0.0.1/tcp/5001
  ipfs daemon --migrate=true > /tmp/ipfs.log 2>&1 &
  sleep 3
fi

echo "Starting satellite_server.py on $PORT..."
exec python -m uvicorn satellite_server:app --host 0.0.0.0 --port 8080
