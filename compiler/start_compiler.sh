#!/bin/bash
# Outpost Compiler Startup Script
# Called by Mac mini via SSH to start the compile service.
# Reports back to Mac mini when live.

MAC_MINI="192.168.0.107"
REPORT_URL="http://${MAC_MINI}:8000/api/v1/compiler/heartbeat"

echo "[compiler] Starting compile service..."

pkill -f compile_service.py 2>/dev/null
sleep 1

cd ~/outpost/compiler
source venv/bin/activate
nohup python3 compile_service.py > /tmp/compiler.log 2>&1 &
COMPILER_PID=$!
echo "[compiler] Started with PID $COMPILER_PID"

sleep 3

if kill -0 $COMPILER_PID 2>/dev/null; then
    echo "[compiler] Compile service is live"
    curl -s -X POST "$REPORT_URL" \
        -H "Content-Type: application/json" \
        -d '{"live": true, "node": "asus_rog", "gpu": "gtx_1660ti", "status": "compiler_live"}' \
        && echo "[compiler] Reported live to Mac mini" \
        || echo "[compiler] Could not reach Mac mini yet"
else
    echo "[compiler] Compile service failed to start"
    echo "[compiler] Check: source venv/bin/activate && pip install numpy uvicorn fastapi"
fi
