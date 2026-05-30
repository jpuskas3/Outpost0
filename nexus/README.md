# nexus/
Integration frame for Paul J. Phillips' Nexus architecture.
Status: FRAMED — Phase 3 implementation target.

## What goes here (from workstation + javelin async repos)
nexus/core/        — bus.js, gateway.js, governance.js, store.js, worker.js
nexus/backend/api/ — main.py (FastAPI sidecar, port 8765, NOT replacing port 8000)
nexus/ocontainer/  — 8 container stubs (live on Samsung, orchestrated by Javelin)

## Core principle (from Paul's ARCHITECTURE.md)
"Nexus adds alongside existing code, leaving legacy systems intact."
Nothing in nexus/ replaces any existing Outpost0 service.

## Samsung integration
Register one Blueprint into existing Flask app:
  from nexus.backend.api.javelin_nexus import nexus_bp
  app.register_blueprint(nexus_bp)
This adds /api/nexus/* routes. No new port needed.

## oContainer build order (Phase 3)
Captain → ZSkipper (zlogic/ = ZTC kernel client on Samsung) → DataFarm
→ Maps/Media/Library (draw from services/ in Outpost0) → DeckBoss → OpenContainer

## Governance merge
virtue_gate.py (Python) + governance.js (JS) share audit log via ledger.db + Redis
