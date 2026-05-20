#!/bin/bash

export DOCKER_HOST="unix:///Users/jp-home/.colima/default/docker.sock"

# Outpost startup cleanup — runs before everything else
# Clears all stale state from previous session

echo "Running startup cleanup..."

# Clear stale user session
rm -f /Users/jp-home/outpost/tmp/current_user.txt
echo "Cleared current_user.txt"

# Stop and remove any orphaned flask-app container
/opt/homebrew/bin/docker stop flask-app 2>/dev/null
/opt/homebrew/bin/docker rm flask-app 2>/dev/null
echo "Cleared orphaned Docker containers"

# Free port 80 if anything is holding it
lsof -ti:80 | xargs kill -9 2>/dev/null
echo "Freed port 80"

# Ensure tmp and instance directories exist with correct permissions
mkdir -p /Users/jp-home/outpost/tmp
mkdir -p /Users/jp-home/outpost/instance
mkdir -p /Users/jp-home/outpost/4instance
chmod -R 755 /Users/jp-home/outpost/tmp
chmod -R 755 /Users/jp-home/outpost/instance
chmod -R 755 /Users/jp-home/outpost/4instance
echo "Directory permissions confirmed"

echo "Startup cleanup complete"
exit 0