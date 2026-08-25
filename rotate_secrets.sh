#!/bin/bash
# Rotate secrets and restart the app
pkill -f "uvicorn satellite_server:app"
pkill -f "shrinkwrap start"

# Regenerate secrets
export OLIVIA_AI_KEY=$(openssl rand -hex 32)
export XEM_PRIVATE_KEY=$(openssl rand -hex 32)
export SHRINKWRAP_SECRET=$(openssl rand -hex 32)

# Restart the app
exec /app/start.sh
