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
if [[ $($DOCKER ps -aq -f name=media-service) ]]; then
  $DOCKER stop media-service 2>/dev/null
  $DOCKER rm media-service 2>/dev/null
fi

# Build
echo "Building media-service..."
if ! $DOCKER build -f "$OUTPOST/services/media/Dockerfile" \
  -t media-service "$OUTPOST/services/media"; then
  echo "Media service build failed."
  exit 1
fi

# Run on outpost-net
echo "Starting media-service..."
if ! $DOCKER run -d --name media-service \
  --network outpost-net \
  --add-host=host.docker.internal:host-gateway \
  -v "$OUTPOST/data/media:/app/data/media" \
  media-service; then
  echo "Media service start failed."
  exit 1
fi

echo "Media service live."
$DOCKER wait media-service