// ─────────────────────────────────────────────────────────────────────
// Outpost API Bridge
// Connects HP laptop UI to Mac mini over LAN or VPN.
// All calls are authenticated with JWT stored locally.
// ─────────────────────────────────────────────────────────────────────

export const MAC_MINI_IP = "192.168.0.107"; // Updated from stale 10.0.0.170
const API_BASE = `http://${MAC_MINI_IP}:8000/api/v1`;
const WS_URL   = `ws://${MAC_MINI_IP}:8000/ws`;

// ── Token management ──
export function saveToken(token: string) {
  localStorage.setItem("outpost_token", token);
}
export function getToken(): string | null {
  return localStorage.getItem("outpost_token");
}
export function clearToken() {
  localStorage.removeItem("outpost_token");
}

function authHeaders(): HeadersInit {
  const token = getToken();
  return {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
}

// ── Health check ──
export async function checkHealth(): Promise<{
  status: string; node: string; version: string;
} | null> {
  try {
    const res = await fetch(`http://${MAC_MINI_IP}:8000/health`, {
      headers: authHeaders(),
    });
    if (!res.ok) return null;
    return await res.json();
  } catch { return null; }
}

// ── Send directive ──
export interface Directive {
  user_utterance: string;
  source: "voice" | "keyboard" | "schedule" | "sensor";
  urgency: "low" | "medium" | "high" | "critical";
  domain: "business" | "personal" | "homelab";
  virtue_tags?: string[];
  deadline?: string | null;
}
export interface DirectiveResponse {
  directive_id: string;
  status: string;
  message: string;
  queued_at: string;
}
export async function sendDirective(
  directive: Directive
): Promise<DirectiveResponse> {
  const res = await fetch(`${API_BASE}/directive`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify(directive),
  });
  if (!res.ok) {
    const err = await res.json();
    throw new Error(err.detail || "Failed to send directive");
  }
  return await res.json();
}

// ── Get directive by ID ──
export async function getDirective(id: string): Promise<any> {
  const res = await fetch(`${API_BASE}/directive/${id}`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error("Directive not found");
  return await res.json();
}

// ── Queue depth ──
export async function getQueueDepth(): Promise<{ queue_depth: number }> {
  const res = await fetch(`${API_BASE}/directive/queue/depth`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error("Could not fetch queue depth");
  return await res.json();
}

// ── WebSocket connection ──
export function connectWebSocket(
  onMessage: (data: any) => void,
  onConnect?: () => void,
  onDisconnect?: () => void
): WebSocket {
  const ws = new WebSocket(WS_URL);

  ws.onopen = () => {
    console.log("[ws] Connected to outpost");
    onConnect?.();
    setInterval(() => {
      if (ws.readyState === WebSocket.OPEN) ws.send("ping");
    }, 25000);
  };
  ws.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data);
      onMessage(data);
    } catch {
      console.warn("[ws] Non-JSON message:", event.data);
    }
  };
  ws.onclose = () => {
    console.log("[ws] Disconnected from outpost");
    onDisconnect?.();
  };
  ws.onerror = (err) => {
    console.error("[ws] Error:", err);
  };
  return ws;
}
