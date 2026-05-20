#!/bin/bash

OUTPOST="$HOME/outpost"
DOCKER="/opt/homebrew/bin/docker"

# Wait for Colima socket — checks both known paths
echo "Waiting for Colima socket..."
socket_wait=0
DOCKER_SOCK=""
until [ -n "$DOCKER_SOCK" ]; do
  if [ -S "$HOME/.colima/default/docker.sock" ]; then
    DOCKER_SOCK="$HOME/.colima/default/docker.sock"
  elif [ -S "$HOME/.colima/docker.sock" ]; then
    DOCKER_SOCK="$HOME/.colima/docker.sock"
  fi
  if [ $socket_wait -ge 60 ]; then
    echo "Timed out waiting for Colima socket."
    exit 1
  fi
  if [ -z "$DOCKER_SOCK" ]; then
    sleep 2
    socket_wait=$((socket_wait + 2))
  fi
done
export DOCKER_HOST="unix://$DOCKER_SOCK"
echo "Colima socket ready at $DOCKER_SOCK"

# Ensure outpost-net exists
if ! $DOCKER network inspect outpost-net > /dev/null 2>&1; then
  $DOCKER network create outpost-net
fi

# Stop and remove existing container
if [[ $($DOCKER ps -aq -f name=library-service) ]]; then
  $DOCKER stop library-service 2>/dev/null
  $DOCKER rm library-service 2>/dev/null
fi

# Ensure library data directory exists
mkdir -p "$OUTPOST/data/library/databases"
mkdir -p "$OUTPOST/data/library/files"
mkdir -p "$OUTPOST/data/library/ai"

# Build
echo "Building library-service..."
if ! $DOCKER build -f "$OUTPOST/services/library/Dockerfile" \
  -t library-service "$OUTPOST/services/library"; then
  echo "Library service build failed."
  exit 1
fi

# Run on outpost-net
echo "Starting library-service..."
if ! $DOCKER run -d --name library-service \
  --network outpost-net \
  --add-host=host.docker.internal:host-gateway \
  -v "$OUTPOST/data/library:/app/data/library" \
  -v "$OUTPOST/data/logs:/app/data/logs" \
  library-service; then
  echo "Library service start failed."
  exit 1
fi

echo "Library service live."
$DOCKER wait library-service