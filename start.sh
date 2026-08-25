#!/bin/bash
set -e

# ======================
# Configuration
# ======================
SECRETS_DIR="/data/secrets"
mkdir -p "$SECRETS_DIR"

# ======================
# Functions
# ======================
# Generate a random 32-byte hex secret
generate_secret() {
  openssl rand -hex 32
}

# Check if a secret is set (non-empty)
is_secret_set() {
  [ -n "$1" ] && [ "$1" != "" ]
}

# Generate XEM key pair (simplified for demo)
generate_xem_keypair() {
  # In a real implementation, use Symbol SDK to generate a key pair
  # This is a placeholder for demonstration
  PRIVATE_KEY=$(generate_secret)
  PUBLIC_KEY=$(echo "$PRIVATE_KEY" | sha256sum | awk '{print $1}')
  echo "$PRIVATE_KEY $PUBLIC_KEY"
}

# ======================
# Auto-Generate Secrets
# ======================
echo "Checking and generating secrets..."

# OliviaAI Key
if ! is_secret_set "$OLIVIA_AI_KEY"; then
  OLIVIA_AI_KEY=$(generate_secret)
  echo "OLIVIA_AI_KEY: Generated"
else
  echo "OLIVIA_AI_KEY: Using existing"
fi

# Goblin Binary Hash
if ! is_secret_set "$EXPECTED_GOBLIN_HASH"; then
  if [ -f "$GOBLIN_PATH" ]; then
    EXPECTED_GOBLIN_HASH=$(sha256sum "$GOBLIN_PATH" | awk '{print $1}')
    echo "EXPECTED_GOBLIN_HASH: Generated from $GOBLIN_PATH"
  else
    EXPECTED_GOBLIN_HASH=$(generate_secret)
    echo "EXPECTED_GOBLIN_HASH: Generated (placeholder, Goblin binary not found)"
  fi
else
  echo "EXPECTED_GOBLIN_HASH: Using existing"
fi

# XEM Keys
if ! is_secret_set "$XEM_PRIVATE_KEY"; then
  XEM_KEYPAIR=$(generate_xem_keypair)
  XEM_PRIVATE_KEY=$(echo "$XEM_KEYPAIR" | awk '{print $1}')
  XEM_PUBLIC_KEY=$(echo "$XEM_KEYPAIR" | awk '{print $2}')
  echo "XEM_PRIVATE_KEY: Generated"
  echo "XEM_PUBLIC_KEY: Generated"
else
  echo "XEM_PRIVATE_KEY: Using existing"
  if ! is_secret_set "$XEM_PUBLIC_KEY"; then
    XEM_PUBLIC_KEY=$(echo "$XEM_PRIVATE_KEY" | sha256sum | awk '{print $1}')
    echo "XEM_PUBLIC_KEY: Generated from XEM_PRIVATE_KEY"
  else
    echo "XEM_PUBLIC_KEY: Using existing"
  fi
fi

# Shrinkwrap.NET Secret
if ! is_secret_set "$SHRINKWRAP_SECRET"; then
  SHRINKWRAP_SECRET=$(generate_secret)
  echo "SHRINKWRAP_SECRET: Generated"
else
  echo "SHRINKWRAP_SECRET: Using existing"
fi

# Database URL (fallback to default if not set)
if ! is_secret_set "$DATABASE_URL"; then
  DATABASE_URL="postgres://user:password@localhost:5432/dbname"
  echo "DATABASE_URL: Using default (override with secrets)"
else
  echo "DATABASE_URL: Using existing"
fi

# ======================
# Export Secrets
# ======================
export OLIVIA_AI_KEY
export EXPECTED_GOBLIN_HASH
export XEM_PRIVATE_KEY
export XEM_PUBLIC_KEY
export SHRINKWRAP_SECRET
export DATABASE_URL

# ======================
# Start Services
# ======================
echo "Starting Shrinkwrap.NET..."
shrinkwrap start --api=0.0.0.0:9094 --secret="$SHRINKWRAP_SECRET" &

# Wait for Shrinkwrap.NET to start (optional)
sleep 5

echo "Starting FastAPI app..."
exec uvicorn satellite_server:app --host 0.0.0.0 --port 8080
