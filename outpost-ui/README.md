# outpost-ui/
Outpost HQ v0.1.0 — HP Laptop 15 (192.168.0.110) desktop cockpit.
Stack: Tauri v1 / SvelteKit / TypeScript.
Location on HP: C:\Users\jpusk\outpost-ui\

## BUG FIXED
api.ts had stale MAC_MINI_IP = "10.0.0.170" (old network).
Corrected to 192.168.0.107 in this repo. Update on HP:
  In C:\Users\jpusk\outpost-ui\src\lib\api.ts, change:
    export const MAC_MINI_IP = "10.0.0.170";
  to:
    export const MAC_MINI_IP = "192.168.0.107";

## File structure
src/
  app.html              HTML shell
  lib/api.ts            Mac mini API client + WebSocket (IP FIXED)
  lib/store.ts          Svelte stores for system state
  lib/db.ts             Local DB placeholder (empty)
  routes/+layout.ts     SSR disabled (SPA mode for Tauri)
  routes/+page.svelte   Full cockpit UI (transparent frame layout)

## Connections
WebSocket: ws://192.168.0.107:8000/ws
API base:  http://192.168.0.107:8000
Token:     http://192.168.0.107:8000/token/jp-home (JWT 24hr)
Compiler:  http://192.168.0.107:8000/api/v1/compiler/status (polled 30s)

## Build
cd C:\Users\jpusk\outpost-ui
npm install
npm run tauri dev    # dev mode
npm run tauri build  # production .exe
