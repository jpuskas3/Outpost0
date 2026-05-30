# Outpost0 — Context Document
Last updated: May 30, 2026 | Phase 0 complete · Phase 1 entry conditions met

---

## What this repo is

Outpost0 is John Puskas's real running system. The "0" series pre-converges
with Paul J. Phillips' async repos (workstation, javelin, nexus).

Roadmap:
1. outpost0 + outpost (async) → unified outpost
2. javelin0 + javelin (async) → unified javelin
3. outpost + nexus (Paul) → final connected system

---

## Hardware

| Machine | Role | IP | Status |
|---------|------|----|--------|
| Mac mini M2 Pro | L0/E8 brain | 192.168.0.107 | 11 services RUNNING |
| Samsung NP350E7C | L2/Craig gateway | 192.168.0.105 | 3 services RUNNING |
| ASUS ROG GA502D | Compiler/GPU | 192.168.0.103 | WoL managed |
| HP Laptop 15 | Cockpit | 192.168.0.110 | Outpost HQ running |
| Arduino Uno | Sensor | USB→HP | Live |
| iPhone | Mobile | Dynamic | WireGuard active |

Network: TP-Link ER605 (192.168.0.1) · EAP225 WiFi · Cisco SF300-24 switch
External: jpoutpost.duckdns.org → Samsung · 80/443 forwarded to Samsung

---

## Mac mini services (supervisord, 11 RUNNING)

outpost_api (8000) · javelin_stack (Docker, 80) · contemplation_engine
execution_engine · task_engine · virtue_gate · rog_wake · serial_listener
library_service · media_service · spatial_service

Memory: Redis 6379 · SQLite (ledger.db/users.db/jpuskas.db) · ChromaDB

---

## Samsung services (systemd, all RUNNING)

Working dir: /home/backup/outpost-gateway/ | User: backup

- outpost-auth-proxy: auth_proxy.py port 5000 (two-layer token gate + session proxy)
- outpost-heartbeat:  outpost-heartbeat.py, 30s → /api/v1/gateway/heartbeat on Mac mini
- outpost-gateway:    nginx Docker port 80

Auth pipeline: iPhone→cellular→Samsung nginx→auth_proxy→Mac mini FastAPI/Flask

Token gate: push_token_to_gateway.sh writes SHA-256 hash to token.hash
Session: HMAC-signed cookie, 24hr TTL, proxied to Mac mini with Bearer token

---

## Repo structure

api/            Mac mini FastAPI (core, models, routes)
app/            Javelin Flask app + all platform templates
services/       Platform microservices (library/media/spatial)
samsung/        Samsung gateway subsystem (auth_proxy.py, heartbeat.py, service files)
compiler/       ROG compile service (STEP: add actual files when received)
outpost-ui/     HP Tauri cockpit (STEP: add src/ when received)
kernel/         Rust ZTC kernel placeholder (Phase 1 build target)
nexus/          Nexus integration frame (Phase 3)
scripts/        JAVELIN.sh and startup scripts
docker/         Dockerfile + nginx.conf (Mac mini Docker)
gui/            wheelhouse.py, login_gui.py
sketches/       Arduino conductor + matrix
wireguard/      iPhone WireGuard config
launchagents/   macOS LaunchAgent plist

---

## Missing / STEP items

- compiler/compile_service.py — paste from ROG WSL2
- compiler/start_compiler.sh  — paste from ROG WSL2
- outpost-ui/src/             — paste from HP
- samsung/nginx.conf          — paste from Samsung
- samsung/run_gateway.sh      — paste from Samsung
- samsung/start_gateway.sh    — paste from Samsung
- samsung/Dockerfile          — paste from Samsung
- api/core/identity_files/core.json      — intentionally off-repo
- api/core/identity_files/character.json — intentionally off-repo
- wireguard/wg0.conf                     — intentionally off-repo

---

## Google Drive documentation

Folder: Formalizing Outpost (1oEp5MngvjiUCZmnr1y1V_zpu8QY_oKiq)
Key docs: Master Checkpoint v2.0 · Formal Scientific Permit · Table Map Sections 1-4
Scientific Journal + Addenda · O/J/W/FRAMEWORK branch docs · Session Handoffs
Nexus Integration Frame (Paul's clues synthesized)

---

## Phase 1 target

Rust ZTC kernel at ~/outpost/kernel/.
Build order: Verifier→Formation→Tower→Anchor-void→Cell geometry→Walker→Routing→Event
See Google Drive TABLE MAP for all ~20 table schemas.

---

Maintained by: John Puskas with Claude Sonnet 4.6
