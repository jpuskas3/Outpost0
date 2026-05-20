#!/bin/bash
# push_token_to_gateway.sh
# Runs on Mac mini. SSHes to Samsung and updates the token hash file.
# Called by key_writer.py after provisioning a new key.
#
# Usage: bash push_token_to_gateway.sh <token_hash> <username>

set -e

TOKEN_HASH="$1"
USERNAME="$2"
SAMSUNG_HOST="192.168.0.105"
SAMSUNG_USER="backup"
SAMSUNG_TOKEN_FILE="/home/backup/outpost-gateway/token.hash"

if [ -z "$TOKEN_HASH" ] || [ -z "$USERNAME" ]; then
    echo "Usage: push_token_to_gateway.sh <token_hash> <username>"
    exit 1
fi

echo "Pushing token hash for user '$USERNAME' to Samsung gateway..."

# Write token hash to Samsung via SSH
ssh -i ~/.ssh/samsung "${SAMSUNG_USER}@${SAMSUNG_HOST}" bash << EOF
mkdir -p /home/backup/outpost-gateway
cat > "${SAMSUNG_TOKEN_FILE}" << 'TOKENEOF'
{
  "username": "${USERNAME}",
  "token_hash": "${TOKEN_HASH}",
  "updated_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
}
TOKENEOF
echo "Token hash written to ${SAMSUNG_TOKEN_FILE}"

# Reload nginx to pick up any config changes
sudo systemctl reload nginx
echo "nginx reloaded"
EOF

echo "Samsung gateway updated successfully."