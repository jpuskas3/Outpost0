import { writable, derived } from "svelte/store";

export const connected            = writable<boolean>(false);
export const nodeStatus           = writable<{ status: string; node: string; version: string } | null>(null);
export const lastDirectiveId      = writable<string | null>(null);
export const lastDirectiveStatus  = writable<string | null>(null);
export const sending              = writable<boolean>(false);
export const sendError            = writable<string | null>(null);
export const queueDepth           = writable<number>(0);
export const scheduledTasks       = writable<number>(0);
export const blockedCount         = writable<number>(0);
export const notPassedCount       = writable<number>(0);
export const arduinoConnected     = writable<boolean>(false);
export const arduinoUptime        = writable<number | null>(null);
export const lastCueFired         = writable<any | null>(null);
export const recentResolutions    = writable<any[]>([]);
export const driftReport          = writable<{
  total_resolutions: number;
  drift_count: number;
  drift_rate: number;
  drift_by_virtue: any[];
} | null>(null);
export const eventFeed            = writable<any[]>([]);
export const alerts               = writable<any[]>([]);

export const systemHealthy = derived(
  [connected, arduinoConnected, driftReport],
  ([$connected, $arduino, $drift]) => {
    if (!$connected) return false;
    if ($drift && $drift.drift_rate > 0.2) return false;
    return true;
  }
);

export function processWsMessage(data: any) {
  const type = data.type || data.event;

  if (type === "system_snapshot") {
    if (data.queues) {
      queueDepth.set(data.queues.directive_queue ?? 0);
      scheduledTasks.set(data.queues.scheduled_tasks ?? 0);
      blockedCount.set(data.queues.blocked ?? 0);
      notPassedCount.set(data.queues.not_passed ?? 0);
    }
    if (data.arduino) {
      arduinoConnected.set(data.arduino.status !== "no_heartbeat");
      arduinoUptime.set(data.arduino.uptime_ms ?? null);
    }
    if (data.ledger) {
      if (data.ledger.recent_resolutions) recentResolutions.set(data.ledger.recent_resolutions);
      if (data.ledger.drift_report)       driftReport.set(data.ledger.drift_report);
    }
    return;
  }
  if (type === "response_token" || type === "response_complete") return;

  eventFeed.update((feed) => [data, ...feed].slice(0, 50));

  switch (type) {
    case "directive_received":    queueDepth.update((n) => n + 1); break;
    case "virtue_audit_complete": if (data.decision === "blocked") blockedCount.update((n) => n + 1); break;
    case "task_scheduled":        scheduledTasks.update((n) => n + 1); queueDepth.update((n) => Math.max(0, n - 1)); break;
    case "task_executing":        scheduledTasks.update((n) => Math.max(0, n - 1)); break;
    case "task_resolved":         scheduledTasks.update((n) => Math.max(0, n - 1)); break;
    case "conductor_cue_fired":   lastCueFired.set(data); break;
    case "arduino_connected":     arduinoConnected.set(true); break;
    case "directive_not_passed":  notPassedCount.update((n) => n + 1); break;
    default:
      if (data.channel === "events:alerts") alerts.update((a) => [data, ...a].slice(0, 20));
  }
}
