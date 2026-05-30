# compiler/
ASUS ROG GA502D (192.168.0.103) — GPU compile node.
Runtime: Windows + WSL2 Fedora (user: jpuskas). FastAPI on port 8001.
GPU: NVIDIA GTX 1660 Ti.

## What it does
Translates high-level DirectiveSpec into GPIO MatrixPayload for Arduino conductor.
Resolves GPIO pin conflicts (collision → +500ms trigger_time offset).
numpy imported for future constraint solving (not yet used).

## Startup (from Windows PowerShell)
wsl bash ~/outpost/compiler/start_compiler.sh

## Mac mini wakes ROG via WoL (rog_wake.py) + SSH port 2222, then calls start_compiler.sh.
## Heartbeat POSTs to: http://192.168.0.107:8000/api/v1/compiler/heartbeat
## Redis key on Mac mini: compiler:heartbeat (5-min TTL)

## If compile service crashes (numpy missing)
wsl bash -c "cd ~/outpost/compiler && source venv/bin/activate && pip install numpy uvicorn fastapi"

## WSL2 path: ~/outpost/compiler/  (Windows: \\wsl$\Fedora\home\jpuskas\outpost\compiler\)
