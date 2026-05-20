#!/bin/bash
set -x

OUTPOST="$HOME/outpost"
VENV="$OUTPOST/api/venv"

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
    echo "Timed out waiting for Colima socket. Exiting."
    exit 1
  fi
  if [ -z "$DOCKER_SOCK" ]; then
    sleep 2
    socket_wait=$((socket_wait + 2))
  fi
done
export DOCKER_HOST="unix://$DOCKER_SOCK"
echo "Colima socket ready at $DOCKER_SOCK"

# Create outpost-net if it doesn't exist
if ! /opt/homebrew/bin/docker network inspect outpost-net > /dev/null 2>&1; then
  echo "Creating outpost-net network..."
  /opt/homebrew/bin/docker network create outpost-net
fi

# Clean up existing flask-app container
if [[ $(/opt/homebrew/bin/docker ps -aq -f name=flask-app) ]]; then
  echo "Stopping existing flask-app container..."
  /opt/homebrew/bin/docker stop flask-app 2>/dev/null
  /opt/homebrew/bin/docker rm flask-app 2>/dev/null
fi

# Free port 80 if in use
if lsof -i :80 > /dev/null 2>&1; then
  echo "Port 80 is in use, freeing it..."
  lsof -ti:80 | xargs kill -9 2>/dev/null
  sleep 1
fi

# Activate unified venv
source "$VENV/bin/activate"

# Verify dependencies
if ! pip show flask_sqlalchemy > /dev/null 2>&1; then
  echo "Missing dependencies. Installing..."
  pip install -r "$OUTPOST/requirements.txt" || { echo "Failed to install dependencies"; exit 1; }
fi

cd "$OUTPOST"

# Ensure directories exist with correct permissions
mkdir -p "$OUTPOST/instance" "$OUTPOST/4instance" "$OUTPOST/tmp"
mkdir -p "$OUTPOST/data/media"
mkdir -p "$OUTPOST/data/library/databases"
mkdir -p "$OUTPOST/data/library/files"
mkdir -p "$OUTPOST/data/library/ai"
chmod -R u+rw "$OUTPOST/instance" "$OUTPOST/4instance" "$OUTPOST/tmp"
chmod -R 755 "$OUTPOST/instance" "$OUTPOST/4instance" "$OUTPOST/tmp"
chmod -R 755 "$OUTPOST/data"

# Create users.db if it doesn't exist
USERS_DB="$OUTPOST/4instance/users.db"
if [ ! -f "$USERS_DB" ]; then
  echo "Creating users.db at $USERS_DB"
  sqlite3 "$USERS_DB" "CREATE TABLE users (username TEXT PRIMARY KEY, password TEXT NOT NULL);" || { echo "Failed to create $USERS_DB"; exit 1; }
  chmod 664 "$USERS_DB"
fi

# Wait for login to complete
echo "Waiting for login to complete..."
waited=0
until [ -f "$OUTPOST/tmp/current_user.txt" ]; do
  if [ $waited -ge 120 ]; then
    echo "Timed out waiting for login. Exiting."
    exit 1
  fi
  sleep 2
  waited=$((waited + 2))
done
echo "Login confirmed — proceeding."

# Read current user
USERNAME=$(cat "$OUTPOST/tmp/current_user.txt")
USER_DB="$OUTPOST/instance/${USERNAME}.db"
TARGET_DB="$OUTPOST/instance/user.db"

# Verify user in users.db
if ! sqlite3 "$USERS_DB" "SELECT 1 FROM users WHERE username='$USERNAME';" | grep -q 1; then
  echo "User $USERNAME not found in users.db. Exiting."
  exit 1
fi

# Verify user database exists
if [ ! -f "$USER_DB" ]; then
  echo "User database $USER_DB not found. Exiting."
  exit 1
fi

# Copy user DB to user.db for container mount
cp "$USER_DB" "$TARGET_DB" || { echo "Failed to copy $USER_DB to $TARGET_DB"; exit 1; }
chmod 664 "$TARGET_DB"

# Set permissions
chmod 664 "$OUTPOST/tmp/current_user.txt" \
          "$OUTPOST/instance/user.db" \
          "$OUTPOST/4instance/users.db" 2>/dev/null

# Check port 80 one more time
if lsof -i :80 > /dev/null 2>&1; then
  echo "Port 80 still in use. Exiting."
  exit 1
fi

# ── Dynamic nginx.conf IP injection ──
# Wait for service containers to be running then inject their IPs
echo "Waiting for service containers to be ready..."
svc_wait=0
until /opt/homebrew/bin/docker ps --filter "name=media-service" --filter "status=running" | grep -q media-service; do
  if [ $svc_wait -ge 60 ]; then
    echo "Timed out waiting for media-service. Proceeding with fallback IPs."
    break
  fi
  sleep 2
  svc_wait=$((svc_wait + 2))
done

# Get current IPs of service containers
MEDIA_IP=$(/opt/homebrew/bin/docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' media-service 2>/dev/null)
SPATIAL_IP=$(/opt/homebrew/bin/docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' spatial-service 2>/dev/null)
LIBRARY_IP=$(/opt/homebrew/bin/docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' library-service 2>/dev/null)

# Use fallback IPs if containers not found
MEDIA_IP=${MEDIA_IP:-172.18.0.3}
SPATIAL_IP=${SPATIAL_IP:-172.18.0.2}
LIBRARY_IP=${LIBRARY_IP:-172.18.0.4}

echo "Service IPs — media: $MEDIA_IP spatial: $SPATIAL_IP library: $LIBRARY_IP"

# Write nginx.conf with actual IPs
cat > "$OUTPOST/docker/nginx.conf" << NGINXEOF
worker_processes auto;
pid /var/run/nginx.pid;

events {
    worker_connections 1024;
}

http {
    include       /etc/nginx/mime.types;
    default_type  application/octet-stream;
    sendfile        on;
    keepalive_timeout  65;

    server {
        listen 80;
        server_name localhost;

        location /static/ {
            alias /app/static/;
            expires 1h;
            add_header Cache-Control "public";
        }

        location ~* \.(css|js|jpg|jpeg|png|gif|ico|woff|woff2|ttf|svg)$ {
            root /app;
            expires -1;
            add_header Cache-Control "no-store, no-cache, must-revalidate";
        }

        location /media-api/ {
            proxy_pass http://${MEDIA_IP}:5001/;
            proxy_set_header Host \$host;
            proxy_set_header X-Real-IP \$remote_addr;
            client_max_body_size 500M;
            proxy_read_timeout 300s;
            proxy_http_version 1.1;
            proxy_set_header Upgrade \$http_upgrade;
            proxy_set_header Connection "upgrade";
        }

        location /spatial-api/ {
            proxy_pass http://${SPATIAL_IP}:5002/;
            proxy_set_header Host \$host;
            proxy_set_header X-Real-IP \$remote_addr;
            proxy_read_timeout 60s;
        }

        location /library-api/ {
            proxy_pass http://${LIBRARY_IP}:5003/;
            proxy_set_header Host \$host;
            proxy_set_header X-Real-IP \$remote_addr;
            proxy_read_timeout 60s;
        }

        location / {
            proxy_pass http://127.0.0.1:5000;
            proxy_set_header Host \$host;
            proxy_set_header X-Real-IP \$remote_addr;
            proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto \$scheme;
        }
    }
}
NGINXEOF

echo "nginx.conf written with live IPs."

# Build and start flask-app container on outpost-net
echo "Building container..."
if ! /opt/homebrew/bin/docker build -f "$OUTPOST/docker/Dockerfile" -t flask-app "$OUTPOST"; then
  echo "Docker build failed."
  exit 1
fi

echo "Starting flask-app container..."
if ! /opt/homebrew/bin/docker run -d --name flask-app \
  --network outpost-net \
  -p 80:80 \
  -p 5000:5000 \
  -v "$OUTPOST/instance:/app/instance" \
  -v "$OUTPOST/4instance:/app/4instance" \
  -v "$OUTPOST/tmp:/app/tmp" \
  -v "$OUTPOST/app/static:/app/static" \
  -v "$OUTPOST/data:/app/data" \
  flask-app; then
  echo "Docker run failed."
  exit 1
fi

# Wait for server to be ready
echo "Waiting for server..."
timeout=30
count=0
until curl --output /dev/null --silent --head --fail http://localhost:80; do
  if [ $count -ge $timeout ]; then
    echo "Timeout waiting for server."
    /opt/homebrew/bin/docker logs flask-app
    exit 1
  fi
  printf '.'
  sleep 1
  count=$((count + 1))
done
echo "Server is up."

# Keep process alive for supervisord
/opt/homebrew/bin/docker wait flask-app