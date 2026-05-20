# Outpost Project — Master Context Document
# Paste this entire document at the start of any new Claude conversation
# to restore full project context immediately

---

## WHO I AM AND WHAT WE ARE BUILDING

I am building a sovereign home AI network called the Outpost. It is a distributed cognitive architecture running across multiple machines I own. No cloud dependencies. No subscriptions. No external data collection. All compute, memory, and intelligence is local and privately owned.

The philosophical foundation: every person who builds this system becomes a sovereign outpost of intelligence — a node that the internet cannot scrape, monetize, or shut down. The collective value of a mesh of such outposts exceeds what any corporate network can generate from passive users. Data flows from one position to another and is appreciated at the source, not extracted by intermediaries.

The system has a virtue core — a fixed set of first principles that govern every action the AI takes. Every task is evaluated against these principles before execution. Every resolution is stored as a behavioral proof. Drift between intended and actual virtue is detected and surfaced to the user.

---

## HARDWARE INVENTORY

### Mac mini M2 Pro — sovereign brain
- 32GB unified RAM, 1TB NVMe SSD, 10-core CPU, 16-core GPU, Apple Neural Engine
- macOS, always on, runs the entire core stack
- Local IP: 10.0.0.170
- WireGuard VPN: 10.8.0.1
- DuckDNS domain: jpoutpost.duckdns.org → 76.116.115.214

### HP Laptop 15 — personal terminal (Windows 11 Home)
- User's personal detachable machine
- Runs Outpost HQ as a native Tauri desktop app
- Local IP: dynamic on wifi

### ASUS ROG GA502D — GPU compute node (Windows 11, factory install untouched)
- AMD Ryzen 7 3750H, NVIDIA GTX 1660 Ti, 16GB RAM, 512GB NVMe
- WSL2 with Fedora running the matrix compile service on port 8001
- Local IP: 10.0.0.129
- Wake-on-LAN: not supported by this BIOS
- Role: GPU matrix compiler, wakes manually, compile service auto-starts on WSL login

### Samsung NP350E7C — sentinel node (Arch Linux, KDE)
- 2012 laptop, Core i3/i5, ~4GB RAM
- Recently recovered from bootloader failure — GRUB reinstalled, fully operational
- Local IP: 10.0.0.130
- Role: network sentinel, timeline tagger, public-facing gateway for Javelin/future services
- Runs Docker, hosts Javelin project
- Has the old Javelin project files — integration in progress
- User: backup (primary), puskas (original user account with old project files)

### Arduino Uno — sole conductor
- Connected to Mac mini via USB at /dev/cu.usbmodem8401
- Running conductor firmware v0.1.0 — matrix interpreter, condition evaluator, EEPROM persistence
- Heartbeat confirmed live, serial listener connected
- Role: sole orchestration authority — holds compiled directive matrix, fires cues autonomously

### Cisco SF300-24 — core switch (NOT YET CONNECTED — pending own router/ISP)
- 24-port 10/100 managed switch
- Planned VLANs: 10 (workstations), 20 (AI core), 30 (IoT), 40 (future lab compute)

### Cisco SF300-08 — access switch (NOT YET CONNECTED)
- 8-port managed switch for workstation tier

### Maxtor 80GB USB — slow cortex
- Connected to Mac mini via USB
- Used for nightly ledger archive and cold storage

### Future hardware planned:
- NAS (Synology DS223 or similar) — long-term inference memory substrate
- Raspberry Pi IoT stack (3x Pi) — lab sensor coordination, Docker cluster head
- Dedicated mini servers (Dell OptiPlex/NUC) — containerized compute cluster

---

## NETWORK STATUS

Currently operating on sibling's wifi router (temporary):
- External IPv4: 76.116.115.214
- All machines on 10.0.0.x subnet
- No switches connected yet — all on wifi
- Port forwarding: NOT yet configured on this router for Outpost
- Javelin (Samsung port 80) — port forwarding previously worked, needs reconfiguration
- WireGuard tunnel: configured but iPhone→Mac mini routing not yet working through pfctl

When user gets own router:
- SF300-24 connects to router
- Static IPs assigned per VLAN
- Port 80 + 8080 → Samsung (public gateway)
- Mac mini stays internal only, never publicly exposed
- DuckDNS or static IP on USB-C drive

---

## SOFTWARE STACK — MAC MINI (ALL RUNNING)

### Services managed by supervisord (auto-start on boot):
1. outpost_api — FastAPI on port 8000, JWT auth, directive receiver
2. virtue_gate — evaluates directives against virtue core, routes to task queue
3. task_engine — priority scoring, deadline scheduling, not-passed decisions
4. execution_engine — picks tasks, searches web via DuckDuckGo, reasons with Ollama, streams response
5. serial_listener — reads Arduino USB serial, converts physical events to memory records

### Infrastructure:
- Redis — task queue, pub/sub event bus, working memory
- Ollama — local LLM runtime (Mistral 7B, Llama3, nomic-embed-text installed)
- ChromaDB — vector store for precedent retrieval
- Colima — Docker runtime (lightweight, no Docker Desktop)
- WireGuard — VPN tunnel configured, iPhone peer added
- DuckDNS updater — cron job every 5 minutes updates jpoutpost.duckdns.org

### Key file locations:
- ~/outpost/api/ — all Python source code
- ~/outpost/api/core/ — virtue_gate.py, task_engine.py, execution_engine.py, ledger.py, serial_listener.py, flash_agent.py, consolidation.py, ws_status.py, auth.py
- ~/outpost/api/routes/ — directives.py
- ~/outpost/api/models/ — directive.py
- ~/outpost/api/main.py — FastAPI entry point with WebSocket
- ~/outpost/ledger/ledger.db — SQLite permanent resolution ledger
- ~/outpost/backups/ — nightly ledger archives
- ~/outpost/sketches/conductor/ — Arduino firmware source
- ~/outpost/wireguard/ — WireGuard keys and configs
- ~/outpost/ddns/update.sh — DuckDNS updater script
- ~/outpost/supervisord.conf — all service definitions
- ~/outpost/logs/ — all service logs

### Token endpoint (no command line needed):
http://10.0.0.170:8000/token/jp-home
Returns JWT token for dashboard login. Valid 24 hours.

---

## SOFTWARE STACK — HP LAPTOP

- Outpost HQ — Tauri native Windows app installed on desktop
- Built from ~/outpost-ui/ (SvelteKit + TypeScript frontend, Rust backend)
- Connects to Mac mini at 10.0.0.170:8000
- Features: directive composer, virtue tag selector, response panel (streaming), timeline viewer, live event feed, token refresh overlay
- Source: C:\Users\jpusk\outpost-ui\

---

## SOFTWARE STACK — ASUS ROG

- WSL2 with Fedora (wsl -d Fedora)
- Matrix compile service: ~/outpost/compiler/compile_service.py
- Runs FastAPI on port 8001
- Windows port proxy: 0.0.0.0:8001 → 172.22.76.135:8001
- Windows Firewall rule: Outpost8001 (TCP inbound)
- Task Scheduler: OutpostCompiler — starts WSL2 compile service on login
- Mac mini can reach it at: http://10.0.0.129:8001/health

---

## SOFTWARE STACK — SAMSUNG (ARCH LINUX)

- Javelin project in /home/puskas/javelin and USB backup at /run/media/backup/JV
- Docker installed, runs Flask app in container on port 80
- Previous role: public-facing web server, port forwarded via router
- Future role: network sentinel, timeline tagger, public gateway for the mesh
- Arch Linux with KDE desktop environment
- Two user accounts: puskas (original), backup (current working user)
- Root partition (sda2) now at 67% after cleanup (was 99%)
- Timeshift removed, journal vacuumed, 16GB free

---

## ARDUINO FIRMWARE

File: ~/outpost/sketches/conductor/conductor.ino
- Compiled and flashed from HP laptop Arduino IDE
- ArduinoJson library installed
- EEPROM persistence — survives power loss, reloads matrix on boot
- Serial protocol: JSON lines at 9600 baud
- Commands: PING, STATUS, CLEAR, LOAD:{json}
- Events emitted: conductor_ready, matrix_loaded, cue_fired, matrix_complete, heartbeat
- Mac mini flash agent: ~/outpost/api/core/flash_agent.py
- Flash agent checks ROG availability first, falls back to local compile

---

## COMPLETE ORIGINAL SOFTWARE BUILD LIST

### Mac mini (9 components — all built):
1. Directive Receiver API (main.py + routes/directives.py)
2. JWT Authentication (core/auth.py)
3. Virtue Gate Module (core/virtue_gate.py)
4. Task Engine + Deadline Scheduler (core/task_engine.py)
5. Ledger Authority (core/ledger.py)
6. Serial Event Listener (core/serial_listener.py)
7. Arduino Flash Agent (core/flash_agent.py)
8. WebSocket Status Server (core/ws_status.py)
9. Memory Consolidation (core/consolidation.py)

### HP Laptop (4 components — all built):
1. Local Account Store (localStorage via Tauri)
2. Directive Composer (+page.svelte)
3. Timeline Viewer (+page.svelte)
4. Token refresh overlay (+page.svelte)

### Arduino (3 components — all built):
1. Matrix Interpreter
2. Condition Evaluator
3. EEPROM Persistence

### ASUS ROG (3 components — built):
1. WSL2 Fedora environment
2. Matrix Compile Service (compile_service.py)
3. WoL Boot Agent (Task Scheduler)

### Samsung (4 components — NOT YET BUILT, Samsung was down):
1. Timeline Tagger Agent
2. Network Sentinel (Snort IDS on mirrored port)
3. Drift Monitor
4. Metrics Scraper (Prometheus)

### NAS (2 components — future hardware):
1. Inference Index Agent
2. Session Slice Builder

### Pi Stack (2 components — future hardware):
1. Cue Receiver Agent
2. Sensor Pipeline

---

## JAVELIN PROJECT (OLD PROJECT — INTEGRATION IN PROGRESS)

Javelin is the predecessor project built on the Samsung running Arch Linux with KDE.
It proved remote iPhone access via Safari works through router port forwarding.

### What Javelin established:
- Flask app in Docker container serving port 80 — worked remotely from iPhone
- PyQt GUI for local login with user-specific SQLite databases
- Multi-container architecture coordinating subapps on ports 5001-5010
- Port 8080 reserved for adaptive HTML interfaces
- User account system accessible locally (PyQt) and remotely (HTML)
- JAVELIN.sh installer script — copies files, configures, makes executable in one run
- Universal data library concept — predecessor to ledger + NAS

### Javelin → Outpost mapping:
- Flask app on port 80 → FastAPI on port 8000
- PyQt login GUI → Tauri HP dashboard
- User SQLite database → Ledger + account store
- Multi-container subapps → Docker stack on Mac mini
- Universal data library → NAS + ChromaDB
- JAVELIN.sh installer → USB-C drive setup process
- AI assistant concept → Ollama execution engine

### Javelin file location:
- Samsung: /home/puskas/javelin
- USB backup: /run/media/backup/JV (58GB drive, mounted at /dev/sdb1)
- Key files: JAVELIN.sh, app.py, login_gui.py, app_gui.py, toolbar_gui.py
- Deployment: copy javelin/ to home, make JAVELIN.sh executable, run it

---

## VIRTUE CORE (USER-DEFINED FIRST PRINCIPLES)

Defined in ~/outpost/api/core/virtue_gate.py:
- Honesty (weight 1.0) — conflict triggers: deceive, fake, spoof, impersonate, lie
- Precision (weight 0.9) — conflict triggers: approximate, guess, assume without checking
- Loyalty (weight 1.0) — conflict triggers: share without consent, expose, leak
- Economy (weight 0.7) — conflict triggers: wasteful, redundant process
- Non-harm (weight 1.0) — conflict triggers: damage, destroy, harm, attack, disable
- Accountability (weight 0.9) — conflict triggers: hide, erase log, delete record, untracked

Any virtue with weight 1.0 conflict = hard block. User must review before proceeding.

---

## ARCHITECTURE DECISIONS (LOCKED)

1. Arduino is the SOLE conductor — no other node has orchestration timing authority
2. ASUS ROG compiles the matrix — GPU constraint solver, returns signed binary
3. Mac mini is the ONLY ledger writer — sole source of truth, never distributed
4. Samsung is the public gateway — only node exposed to internet, Mac mini stays internal
5. Intelligence is BACKLOADED — system reasons ahead of time, acts on schedule or not at all
6. On time or not passed — no partial execution, no late delivery
7. No VPN service — WireGuard protocol runs on own hardware only, no company in the middle
8. No external APIs — DuckDNS is the only external touch point (temporary until static IP)
9. PWA first, React Native second for iPhone app
10. Javelin's JAVELIN.sh installer pattern → USB-C drive setup process

---

## NEXT ITEMS ON BUILD LIST (IN ORDER)

1. Generate master context document — DONE (this file)
2. Samsung sentinel software — timeline tagger, IDS, metrics (READY TO BUILD)
3. Javelin integration — extract auth layer, GPG session structure, port 80 serving
4. USB-C drive setup process — account creation, GPG keypair, session manifest writer
5. PWA iPhone app — Svelte-based, installs to iPhone home screen, full HQ access
6. WireGuard iPhone routing fix — OR replace with Samsung as direct gateway
7. Mac mini auth service — GPG verification, user account store, session management
8. Connect switches — when own router arrives, one afternoon of work
9. React Native app — after PWA is stable, media portal on port 8002
10. NAS — when hardware arrives, inference index agent, session slice builder
11. Pi IoT stack — when hardware arrives, lab sensor coordination

---

## OPEN ISSUES

1. WireGuard iPhone routing — pfctl rdr rules not working on macOS, iPhone can't reach Mac mini API through tunnel. Samsung gateway approach may replace this entirely.
2. Outpost HQ token expires every 24 hours — token refresh overlay built into dashboard, get new token at http://10.0.0.170:8000/token/jp-home
3. Pong events showing in live feed — filter working but verify in production
4. Execution engine logs empty in some sessions — Redis connection drop causes silent failure, restart redis to fix
5. Samsung root partition was 99% full — cleaned to 67%, Timeshift removed, needs partition resize eventually (sda2 50GB → 100GB, steal from sda3 which has 808GB)
6. ASUS ROG WSL2 port proxy resets on reboot — may need to add to Task Scheduler

---

## KEY COMMANDS

### Mac mini — start everything:
```bash
cd ~/outpost && supervisorctl -c supervisord.conf status
# If stopped:
supervisorctl -c ~/outpost/supervisord.conf restart all
redis-cli ping  # should return PONG
```

### Mac mini — get fresh token:
```
http://10.0.0.170:8000/token/jp-home
```

### Mac mini — check execution engine:
```bash
tail -f ~/outpost/logs/execution_engine.log
```

### ASUS ROG — start compile service:
```powershell
wsl -d Fedora
cd ~/outpost/compiler && source venv/bin/activate && python3 compile_service.py &
```

### Samsung — check Javelin:
```bash
docker ps
curl http://10.0.0.130:80
```

### Arduino — check heartbeat:
```bash
redis-cli get arduino:heartbeat
```

---

## THE BIGGER VISION

This system is not a homelab. It is a declaration of architectural sovereignty.

Each person who builds one becomes a node that the internet cannot scrape, rate-limit, monetize, or shut down. The corporate network's value comes from aggregating millions of passive users. This inverts that — each user becomes an active outpost with more contextual intelligence about their own domain than any corporate system can generate from the outside.

The mesh of such outposts, each doing business and sharing information on their own terms, generates collective value that no single corporate network can match — because the intelligence is deep, local, owned, and backed by a track record of integrity.

One outpost at a time. No ceiling.
