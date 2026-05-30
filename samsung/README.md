# samsung/
Samsung NP350E7C (192.168.0.105) — L2/Craig boundary gateway.

## Runtime location: /home/backup/outpost-gateway/

## Services (systemd, all running)
- outpost-auth-proxy  — auth_proxy.py on port 5000 (two-layer token gate + session proxy)
- outpost-heartbeat   — outpost-heartbeat.py, 30s heartbeat to Mac mini /api/v1/gateway/heartbeat
- outpost-gateway     — nginx Docker on port 80

## Deploy
```bash
sudo cp samsung/systemd/*.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now outpost-auth-proxy outpost-heartbeat outpost-gateway
```

## Environment secrets (.env — never committed)
Create /home/backup/outpost-gateway/.env:
```
SESSION_SECRET=<secret>
OUTPOST_API=http://192.168.0.107:8000
OUTPOST_UI=http://192.168.0.107:80
```

## Hardware
- LAN IP: 192.168.0.105 (wired via SF300-24)
- Ethernet MAC: b8:88:e3:6c:71:4a
- OS: Arch Linux, user: backup
- Port forwarding: ER605 80/443 → 192.168.0.105

## Two-layer auth model
Layer 1 (/verify): nginx auth_request checks X-Outpost-Token against token.hash (SHA-256)
Layer 2 (/gateway/login): username+password verified against Mac mini /api/v1/login
Token written to token.hash by push_token_to_gateway.sh on Mac mini

## Token flow
Mac mini issues JWT → push_token_to_gateway.sh SHA-256 hashes it
→ writes to /home/backup/outpost-gateway/token.hash
→ auth proxy Layer 1 gate arms
