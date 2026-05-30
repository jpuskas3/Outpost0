<script lang="ts">
  import { onMount, onDestroy } from "svelte";
  import { invoke } from "@tauri-apps/api/core";
  import {
    checkHealth, sendDirective, connectWebSocket,
    saveToken, clearToken, getToken, type Directive,
  } from "$lib/api";
  import {
    connected, nodeStatus, sending, sendError,
    lastDirectiveId, lastDirectiveStatus,
    queueDepth, scheduledTasks, notPassedCount,
    arduinoConnected, recentResolutions, driftReport,
    eventFeed, alerts, systemHealthy, processWsMessage,
  } from "$lib/store";
  import { MAC_MINI_IP } from "$lib/api";

  let aiPanelExpanded = false;
  let leftPanelSection: "results" | "automation" | "projects" = "results";
  let expandedService: string | null = null;
  let alwaysOnTop = false;
  let pinnedObjects: { id: string; content: string; x: number; y: number; type: string }[] = [];

  const platforms = [
    { id: "profile",   label: "Profile",   built: false },
    { id: "schedule",  label: "Schedule",  built: false },
    { id: "projects",  label: "Projects",  built: false },
    { id: "labs",      label: "Labs",      built: false },
    { id: "comms",     label: "Comms",     built: false },
    { id: "maps",      label: "Maps",      built: false },
    { id: "media",     label: "Media",     built: false },
    { id: "network",   label: "Network",   built: false },
    { id: "library",   label: "Library",   built: false },
    { id: "files",     label: "Files",     built: false },
  ];
  let activePlatform: string | null = null;

  let utterance = "";
  let urgency: Directive["urgency"] = "medium";
  let domain: Directive["domain"] = "homelab";
  let virtue_tags: string[] = ["precision", "accountability"];
  let deadline = "";
  let directiveLocked = false;
  let activeDirectiveId: string | null = null;

  let clarifyText = "";
  let clarifySubmitting = false;
  let aiQuestion: string | null = null;
  let clarifyTextarea: HTMLTextAreaElement;

  let loginUsername = "";
  let loginPassword = "";
  let showLoginInput = !getToken();
  let loginError = "";
  let loginSubmitting = false;

  let reasoningLines: { text: string; ts: string }[] = [];
  let responseText = "";
  let responseSources: any[] = [];
  let responding = false;

  let selectedResolution: any | null = null;

  let serviceStates: Record<string, any> = {};
  let serviceErrors: Record<string, string> = {};
  let activeTask: any | null = null;
  let contemplationDepth = 0;
  let compilerLive = false;
  let compilerLabel = "compiler offline";

  let automations: { id: string; name: string; trigger: string; action: string; active: boolean }[] = [];
  let newAutomationName = "";
  let newAutomationTrigger = "";
  let newAutomationAction = "";

  let projects: { id: string; name: string; status: string; created: string }[] = [];
  let newProjectName = "";

  let serviceResults: { id: string; service: string; content: string; ts: string; pinned: boolean }[] = [];

  let ws: WebSocket | null = null;
  let reconnectTimer: ReturnType<typeof setTimeout>;
  let compilerTimer: ReturnType<typeof setInterval>;

  let reasoningBox: HTMLDivElement;
  let responseBox: HTMLDivElement;
  let resultsBox: HTMLDivElement;

  const services = [
    { id: "execution_engine",    label: "exec",        icon: "◎" },
    { id: "contemplation_engine",label: "contemplate", icon: "◈" },
    { id: "serial_listener",     label: "arduino",     icon: "⬡" },
    { id: "rog_wake",            label: "compiler",    icon: "▣" },
    { id: "virtue_gate",         label: "virtue",      icon: "⚖" },
    { id: "task_engine",         label: "tasks",       icon: "▶" },
    { id: "outpost_api",         label: "api",         icon: "◉" },
  ];

  function addReasoning(text: string) {
    const ts = new Date().toLocaleTimeString();
    reasoningLines = [...reasoningLines, { text, ts }];
    setTimeout(() => { if (reasoningBox) reasoningBox.scrollTop = reasoningBox.scrollHeight; }, 20);
  }

  function addServiceResult(service: string, content: string) {
    const id = crypto.randomUUID();
    serviceResults = [{ id, service, content, ts: new Date().toLocaleTimeString(), pinned: false }, ...serviceResults].slice(0, 50);
    setTimeout(() => { if (resultsBox) resultsBox.scrollTop = 0; }, 20);
  }

  function pinResult(result: typeof serviceResults[0]) {
    const id = crypto.randomUUID();
    pinnedObjects = [...pinnedObjects, {
      id, content: `[${result.service}] ${result.content}`,
      x: 100 + Math.random() * 200, y: 100 + Math.random() * 200, type: "result"
    }];
    serviceResults = serviceResults.map(r => r.id === result.id ? { ...r, pinned: true } : r);
  }

  function unpinObject(id: string) { pinnedObjects = pinnedObjects.filter(o => o.id !== id); }

  function dragPin(e: MouseEvent, id: string) {
    const start = { x: e.clientX, y: e.clientY };
    const obj = pinnedObjects.find(o => o.id === id);
    if (!obj) return;
    const orig = { x: obj.x, y: obj.y };
    function onMove(ev: MouseEvent) {
      pinnedObjects = pinnedObjects.map(o =>
        o.id === id ? { ...o, x: orig.x + ev.clientX - start.x, y: orig.y + ev.clientY - start.y } : o
      );
    }
    function onUp() { window.removeEventListener("mousemove", onMove); window.removeEventListener("mouseup", onUp); }
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  }

  async function toggleAlwaysOnTop() {
    alwaysOnTop = !alwaysOnTop;
    try { await invoke("set_always_on_top", { onTop: alwaysOnTop }); } catch (e) {}
  }

  async function minimizeToTray() {
    try { await invoke("minimize_to_tray"); } catch (e) {}
  }

  function dragWindow(e: MouseEvent) {
    if ((e.target as HTMLElement).closest(".no-drag")) return;
    try { invoke("start_drag"); } catch {}
  }

  async function captureScreen() {
    try {
      const stream = await (navigator.mediaDevices as any).getDisplayMedia({ video: true, audio: false });
      const track = stream.getVideoTracks()[0];
      const cap = new (window as any).ImageCapture(track);
      const bitmap = await cap.grabFrame();
      const canvas = document.createElement("canvas");
      canvas.width = bitmap.width; canvas.height = bitmap.height;
      canvas.getContext("2d")?.drawImage(bitmap, 0, 0);
      track.stop();
      return canvas.toDataURL("image/png").split(",")[1];
    } catch (e) { return null; }
  }

  async function checkCompiler() {
    try {
      const res = await fetch(`http://${MAC_MINI_IP}:8000/api/v1/compiler/status`);
      if (res.ok) {
        const data = await res.json();
        compilerLive = data.live ?? false;  // matches HP api.ts
        compilerLabel = compilerLive ? "compiler live" : "compiler offline";
        serviceStates["rog_wake"] = { live: compilerLive };
      }
    } catch { compilerLive = false; }
  }

  function showLoginPrompt(reason = "") {
    clearToken(); loginUsername = ""; loginPassword = "";
    loginError = reason; showLoginInput = true;
    ws?.close(); connected.set(false);
  }

  function connectWs() {
    ws = connectWebSocket(
      (data) => {
        if (data.type === "system_snapshot") {
          if (data.queues?.contemplation !== undefined) contemplationDepth = data.queues.contemplation;
          if (data.service_errors) serviceErrors = data.service_errors;
          if (data.active_task !== undefined) activeTask = data.active_task;
          if (data.ledger?.recent_resolutions) recentResolutions.set(data.ledger.recent_resolutions);
          processWsMessage(data); return;
        }
        if (data.event === "clarification_needed") {
          aiQuestion = data.question ?? "The AI needs clarification.";
          addReasoning(`? AI question: "${data.question ?? ""}"`);
          setTimeout(() => { if (clarifyTextarea) clarifyTextarea.focus(); }, 50); return;
        }
        if (data.event === "clarification_received") { aiQuestion = null; addReasoning("✓ Clarification received — recalibrating"); return; }
        if (data.event === "task_aborted") { directiveLocked = false; activeDirectiveId = null; aiQuestion = null; activeTask = null; addReasoning(`⊘ Aborted — ${data.reason ?? ""}`); return; }
        if (data.event === "task_resolved") { addServiceResult("exec", `Resolved: ${data.outcome ?? ""}`); addReasoning(`✓ Resolved — ${data.outcome ?? ""}`); directiveLocked = false; activeDirectiveId = null; aiQuestion = null; activeTask = null; return; }
        if (data.event === "rehearsal_complete") { addServiceResult("session", `Rehearsal complete — ${data.spine_anchors ?? 0} anchors`); addReasoning(`◈ Rehearsal complete — ${data.spine_anchors ?? 0} spine anchors — ${data.total_resolutions ?? 0} resolutions — AI is warm`); return; }
        if (data.event === "reasoning_step") { addReasoning(data.message ?? ""); }
        else if (data.event === "task_executing") { addReasoning(`▶ Task started — ${data.directive_id?.slice(0,8) ?? ""}`); directiveLocked = true; }
        else if (data.event === "response_token") { responding = true; responseText += data.token; setTimeout(() => { if (responseBox) responseBox.scrollTop = responseBox.scrollHeight; }, 20); }
        else if (data.event === "response_complete") { responding = false; responseSources = data.sources || []; responseText = data.full_response || responseText; addReasoning(`◎ Response complete — ${responseSources.length} sources`); addServiceResult("exec", `Response ready — ${responseSources.length} sources`); }
        else { processWsMessage(data); }
      },
      () => { connected.set(true); addReasoning("◉ Connected to outpost"); },
      () => { connected.set(false); addReasoning("◉ Disconnected — reconnecting..."); reconnectTimer = setTimeout(connectWs, 5000); }
    );
  }

  async function tryConnect() {
    const health = await checkHealth();
    if (health) { nodeStatus.set(health); connectWs(); return true; }
    return false;
  }

  onMount(async () => {
    if (getToken()) {
      const ok = await tryConnect();
      if (!ok) showLoginPrompt("Could not reach outpost — please log in again");
      else { await checkCompiler(); compilerTimer = setInterval(checkCompiler, 30000); }
    }
  });

  onDestroy(() => { ws?.close(); clearTimeout(reconnectTimer); clearInterval(compilerTimer); });

  async function handleLogin() {
    if (!loginUsername.trim() || !loginPassword.trim()) { loginError = "Please enter both username and password"; return; }
    loginError = ""; loginSubmitting = true;
    try {
      const res = await fetch(`http://${MAC_MINI_IP}:8000/api/v1/login`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: loginUsername.trim(), password: loginPassword.trim() })
      });
      const data = await res.json();
      if (!res.ok) { loginError = data.error || "Login failed"; return; }
      saveToken(data.token);
      const ok = await tryConnect();
      if (ok) { showLoginInput = false; loginUsername = ""; loginPassword = ""; await checkCompiler(); compilerTimer = setInterval(checkCompiler, 30000); }
      else { loginError = "Connected but could not reach outpost API"; clearToken(); }
    } catch (e: any) { loginError = "Could not reach outpost — is it running?"; }
    finally { loginSubmitting = false; }
  }

  async function handleSend() {
    if (!utterance.trim()) return;
    responseText = ""; responseSources = []; responding = false; aiQuestion = null;
    sending.set(true); sendError.set(null);
    addReasoning(`— Directive: "${utterance.slice(0,60)}${utterance.length > 60 ? "..." : ""}"`);
    try {
      const result = await sendDirective({ user_utterance: utterance, source: "keyboard", urgency, domain, virtue_tags, deadline: deadline || null });
      activeDirectiveId = result.directive_id;
      lastDirectiveId.set(result.directive_id); lastDirectiveStatus.set(result.status);
      directiveLocked = true; utterance = ""; deadline = "";
    } catch (e: any) {
      directiveLocked = false;
      if (e.message?.includes("401") || e.message?.toLowerCase().includes("token")) showLoginPrompt("Session expired — please log in again");
      else sendError.set(e.message);
    } finally { sending.set(false); }
  }

  async function handleClarify() {
    if (!clarifyText.trim() || !activeDirectiveId || clarifySubmitting) return;
    clarifySubmitting = true;
    const wasAnswering = !!aiQuestion;
    addReasoning(wasAnswering ? `↩ Answer: "${clarifyText.slice(0,80)}"` : `↩ Context: "${clarifyText.slice(0,80)}"`);
    try {
      const token = getToken();
      await fetch(`http://${MAC_MINI_IP}:8000/api/v1/clarify`, {
        method: "POST", headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
        body: JSON.stringify({ directive_id: activeDirectiveId, clarification: clarifyText.trim(), answering_question: wasAnswering })
      });
      clarifyText = ""; if (wasAnswering) aiQuestion = null;
    } catch (e: any) { addReasoning(`⚠ Clarify failed — ${e.message}`); }
    finally { clarifySubmitting = false; }
  }

  async function handleAbort() {
    if (!activeDirectiveId) return;
    addReasoning("⊘ Abort requested");
    try {
      const token = getToken();
      await fetch(`http://${MAC_MINI_IP}:8000/api/v1/abort`, {
        method: "POST", headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
        body: JSON.stringify({ directive_id: activeDirectiveId })
      });
    } catch (e: any) { addReasoning(`⚠ Abort failed — ${e.message}`); }
  }

  async function handleScreenCapture() {
    addReasoning("◎ Capturing screen for AI...");
    const b64 = await captureScreen();
    if (b64) { pinnedObjects = [...pinnedObjects, { id: crypto.randomUUID(), content: `data:image/png;base64,${b64}`, x: 200, y: 150, type: "image" }]; addReasoning("◎ Screen captured — pinned to workspace"); }
    else addReasoning("⚠ Screen capture failed or cancelled");
  }

  function addAutomation() {
    if (!newAutomationName.trim()) return;
    automations = [...automations, { id: crypto.randomUUID(), name: newAutomationName, trigger: newAutomationTrigger, action: newAutomationAction, active: true }];
    newAutomationName = ""; newAutomationTrigger = ""; newAutomationAction = "";
  }

  function addProject() {
    if (!newProjectName.trim()) return;
    projects = [...projects, { id: crypto.randomUUID(), name: newProjectName, status: "active", created: new Date().toLocaleDateString() }];
    newProjectName = "";
  }

  function toggleTag(tag: string) { virtue_tags = virtue_tags.includes(tag) ? virtue_tags.filter(t => t !== tag) : [...virtue_tags, tag]; }

  const allVirtues = ["honesty","precision","loyalty","economy","non_harm","accountability"];

  function formatTime(iso: string) { try { return new Date(iso).toLocaleTimeString(); } catch { return ""; } }
  function outcomeColor(outcome: string) { if (outcome === "success") return "#1D9E75"; if (outcome === "failed") return "#E24B4A"; if (outcome === "aborted") return "#BA7517"; return "#555"; }
  function parseJson(raw: any): any { if (!raw) return null; if (typeof raw === "object") return raw; try { return JSON.parse(raw); } catch { return null; } }
  function serviceActive(id: string): boolean { if (id === "rog_wake") return compilerLive; if (id === "serial_listener") return $arduinoConnected; if (id === "outpost_api") return $connected; return true; }
</script>

<!-- See full source at C:\Users\jpusk\outpost-ui\src\routes\+page.svelte on HP -->
<!-- This is the complete Outpost HQ cockpit UI — transparent frame layout -->
<!-- Top bar: platform nav | Left bar: results/automation/projects -->
<!-- Center: transparent workspace with pinned objects | Right: AI panel -->
<!-- Bottom bar: service status strip -->

<!-- ROOT FRAME -->
<div class="frame">
  {#if showLoginInput}
    <div class="overlay">
      <div class="token-card">
        <h2>Outpost access</h2>
        {#if loginError}<p class="error">{loginError}</p>{:else}<p>Log in to connect to your outpost.</p>{/if}
        <input type="text" bind:value={loginUsername} placeholder="Username" class="token-input" autocomplete="username" on:keydown={(e) => e.key === "Enter" && handleLogin()} />
        <input type="password" bind:value={loginPassword} placeholder="Password" class="token-input" autocomplete="current-password" on:keydown={(e) => e.key === "Enter" && handleLogin()} />
        <button class="btn-green" on:click={handleLogin} disabled={loginSubmitting}>{loginSubmitting ? "Connecting..." : "Connect"}</button>
      </div>
    </div>
  {/if}

  <div class="top-bar" on:mousedown={dragWindow}>
    <div class="top-left no-drag">
      <span class="logo">⬡ Outpost</span>
      <span class="status-dot" class:green={$systemHealthy} class:red={!$systemHealthy}></span>
      <span class="muted small">{$connected ? "sovereign" : "disconnected"}</span>
    </div>
    <nav class="platform-nav no-drag">
      {#each platforms as p}
        <button class="platform-btn" class:active={activePlatform === p.id} class:dimmed={!p.built} on:click={() => activePlatform = activePlatform === p.id ? null : p.id}>{p.label}</button>
      {/each}
    </nav>
    <div class="top-right no-drag">
      <span class="arduino-dot" class:active={$arduinoConnected} title={$arduinoConnected ? "conductor live" : "conductor offline"}>⬡</span>
      <span class="compiler-dot" class:active={compilerLive} title={compilerLabel}>▣</span>
      <button class="icon-btn" class:active={alwaysOnTop} on:click={toggleAlwaysOnTop} title="Always on top">⊕</button>
      <button class="icon-btn" on:click={() => showLoginPrompt()} title="Log in again">⚿</button>
      <button class="icon-btn" on:click={minimizeToTray} title="Minimize to tray">_</button>
    </div>
  </div>

  <div class="main-area">
    <div class="left-bar">
      <div class="left-tabs">
        <button class="tab-btn" class:active={leftPanelSection === "results"} on:click={() => leftPanelSection = "results"}>Results</button>
        <button class="tab-btn" class:active={leftPanelSection === "automation"} on:click={() => leftPanelSection = "automation"}>Automate</button>
        <button class="tab-btn" class:active={leftPanelSection === "projects"} on:click={() => leftPanelSection = "projects"}>Projects</button>
      </div>
      {#if leftPanelSection === "results"}
        <div class="left-section">
          <div class="section-header">Service Results</div>
          <div class="results-feed" bind:this={resultsBox}>
            {#if serviceResults.length === 0}<p class="empty">No results yet</p>
            {:else}{#each serviceResults as result}
              <div class="result-item" class:pinned={result.pinned}>
                <div class="result-header"><span class="result-service">{result.service}</span><span class="result-ts">{result.ts}</span>{#if !result.pinned}<button class="pin-btn" on:click={() => pinResult(result)} title="Pin to workspace">⊕</button>{/if}</div>
                <div class="result-content">{result.content}</div>
              </div>
            {/each}{/if}
          </div>
        </div>
      {/if}
      {#if leftPanelSection === "automation"}
        <div class="left-section">
          <div class="section-header">Automations</div>
          <div class="automation-list">{#each automations as a}<div class="automation-item"><div class="automation-name">{a.name}</div><div class="automation-detail muted small">{a.trigger} → {a.action}</div><div class="automation-status" class:active={a.active}>{a.active ? "active" : "paused"}</div></div>{/each}</div>
          <div class="automation-form"><div class="form-label">New automation</div><input class="field-input" placeholder="Name" bind:value={newAutomationName} /><input class="field-input" placeholder="Trigger" bind:value={newAutomationTrigger} /><input class="field-input" placeholder="Action" bind:value={newAutomationAction} /><button class="btn-green small" on:click={addAutomation}>Add</button></div>
        </div>
      {/if}
      {#if leftPanelSection === "projects"}
        <div class="left-section">
          <div class="section-header">Projects</div>
          <div class="project-list">{#each projects as p}<div class="project-item"><div class="project-name">{p.name}</div><div class="project-meta muted small">{p.status} · {p.created}</div></div>{/each}</div>
          <div class="project-form"><input class="field-input" placeholder="New project name" bind:value={newProjectName} /><button class="btn-green small" on:click={addProject}>Create</button></div>
        </div>
      {/if}
    </div>

    <div class="center">
      {#if activePlatform}<div class="platform-panel no-drag"><div class="platform-panel-header"><span>{platforms.find(p => p.id === activePlatform)?.label}</span><button class="close-btn" on:click={() => activePlatform = null}>✕</button></div><div class="platform-panel-body"><p class="empty">{platforms.find(p => p.id === activePlatform)?.label} platform — not yet built</p></div></div>{/if}
      {#if aiQuestion}<div class="ai-question-float no-drag"><div class="aq-label">AI question</div><div class="aq-text">{aiQuestion}</div><div class="aq-hint">Type your answer in the clarify box →</div></div>{/if}
      {#each pinnedObjects as obj}<div class="pinned-object no-drag" style="left:{obj.x}px; top:{obj.y}px" on:mousedown={(e) => dragPin(e, obj.id)}>{#if obj.type === "image"}<img src={obj.content} alt="screen capture" class="pinned-image" />{:else}<div class="pinned-text">{obj.content}</div>{/if}<button class="unpin-btn" on:click={() => unpinObject(obj.id)}>✕</button></div>{/each}
      <button class="capture-btn no-drag" on:click={handleScreenCapture} title="Share screen with AI">◎ share screen</button>
    </div>

    <div class="right-strip" class:expanded={aiPanelExpanded}>
      {#if !aiPanelExpanded}
        <div class="strip-collapsed"><span class="ai-state-dot" style="color:{directiveLocked ? '#1D9E75' : $connected ? '#534AB7' : '#555'}" title={directiveLocked ? "thinking" : $connected ? "ready" : "offline"}>●</span><button class="expand-btn" on:click={() => aiPanelExpanded = true} title="Expand AI panel">‹</button></div>
      {:else}
        <div class="ai-panel">
          <div class="ai-panel-header"><span class="ai-title">AI</span><span class="ai-state-label" style="color:{directiveLocked ? '#1D9E75' : '#555'}">{directiveLocked ? "thinking" : "ready"}</span><button class="expand-btn" on:click={() => aiPanelExpanded = false} title="Collapse">›</button></div>
          <div class="ai-stats"><div class="ai-stat"><div class="ai-stat-val">{$queueDepth}</div><div class="ai-stat-lbl">queued</div></div><div class="ai-stat"><div class="ai-stat-val" style="color:#534AB7">{contemplationDepth}</div><div class="ai-stat-lbl">thinking</div></div><div class="ai-stat"><div class="ai-stat-val">{$driftReport?.total_resolutions ?? 0}</div><div class="ai-stat-lbl">resolved</div></div><div class="ai-stat warn" class:active={$notPassedCount > 0}><div class="ai-stat-val">{$notPassedCount}</div><div class="ai-stat-lbl">not passed</div></div></div>
          <div class="four-box">
            <div class="ai-box"><div class="box-label">Directive</div><textarea bind:value={utterance} placeholder="Tell your outpost what to do..." rows={3}></textarea><div class="box-row"><select bind:value={urgency} class="mini-select"><option value="low">low</option><option value="medium">medium</option><option value="high">high</option><option value="critical">critical</option></select><select bind:value={domain} class="mini-select"><option value="personal">personal</option><option value="business">business</option><option value="homelab">homelab</option></select></div><div class="virtue-row">{#each allVirtues as v}<button class="vtag" class:active={virtue_tags.includes(v)} on:click={() => toggleTag(v)}>{v}</button>{/each}</div>{#if $sendError}<div class="err">{$sendError}</div>{/if}<div class="box-actions"><button class="btn-green" on:click={handleSend} disabled={$sending || !$connected}>{$sending ? "Sending..." : !$connected ? "Offline" : "Send"}</button>{#if directiveLocked}<button class="btn-abort" on:click={handleAbort}>⊘</button>{/if}</div></div>
            <div class="ai-box" class:answering={!!aiQuestion}><div class="box-label">{aiQuestion ? "Answer" : "Clarify"}{#if directiveLocked && !aiQuestion}<span class="live-dot">●</span>{/if}{#if aiQuestion}<span class="answer-badge">answer expected</span>{/if}</div><textarea bind:this={clarifyTextarea} bind:value={clarifyText} placeholder={aiQuestion ? "Type your answer..." : directiveLocked ? "Inject context..." : "Waiting..."} rows={3} on:keydown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) handleClarify(); }}></textarea><button class="btn-clarify" class:answering={!!aiQuestion} on:click={handleClarify} disabled={!clarifyText.trim() || !activeDirectiveId || clarifySubmitting}>{clarifySubmitting ? "..." : aiQuestion ? "Send answer" : "Inject"}</button></div>
            <div class="ai-box"><div class="box-label">Reasoning{#if directiveLocked}<span class="pulse">●</span>{/if}</div><div class="reasoning-feed" bind:this={reasoningBox}>{#if reasoningLines.length === 0}<p class="empty">Waiting...</p>{:else}{#each reasoningLines as line}<div class="r-line"><span class="r-ts">{line.ts}</span><span class="r-text">{line.text}</span></div>{/each}{/if}</div></div>
            <div class="ai-box"><div class="box-label">Response{#if responding}<span class="streaming">streaming...</span>{/if}</div><div class="response-feed" bind:this={responseBox}>{#if !responseText && !responding}<p class="empty">Response will appear here...</p>{:else}<div class="response-text">{responseText}</div>{#if responseSources.length > 0}<div class="sources">{#each responseSources as s}<span class="source">{s.title}</span>{/each}</div>{/if}{/if}</div></div>
          </div>
          <div class="ai-resolutions"><div class="box-label">Resolutions<span class="hint">click to inspect</span></div>{#if $recentResolutions.length === 0}<p class="empty">None yet</p>{:else}{#each $recentResolutions.slice(0,5) as res}<div class="res-row clickable" on:click={() => selectedResolution = res}><span class="res-out" style="color:{outcomeColor(res.outcome)}">{res.outcome}</span><span class="res-utt">{(res.directive_raw || res.user_utterance || "").slice(0,50)}</span><span class="res-time">{formatTime(res.resolved_at)}</span></div>{/each}{/if}</div>
        </div>
      {/if}
    </div>
  </div>

  <div class="bottom-bar">
    <div class="service-strip">
      {#each services as svc}
        <div class="svc-wrap">
          {#if expandedService === svc.id}<div class="svc-card"><div class="svc-card-header"><span>{svc.label}</span><button class="close-btn" on:click={() => expandedService = null}>✕</button></div><div class="svc-card-body">{#if serviceErrors[svc.id]}<div class="svc-error">{serviceErrors[svc.id]}</div>{:else}<div class="svc-ok">{serviceActive(svc.id) ? "running" : "offline"}</div>{/if}{#if svc.id === "rog_wake"}<div class="svc-detail">{compilerLabel}</div>{/if}{#if svc.id === "serial_listener"}<div class="svc-detail">{$arduinoConnected ? "conductor live" : "conductor offline"}</div>{/if}{#if svc.id === "contemplation_engine"}<div class="svc-detail">{contemplationDepth} questions in queue</div>{/if}</div></div>{/if}
          <button class="svc-btn" class:active={serviceActive(svc.id)} class:error={!!serviceErrors[svc.id]} on:click={() => expandedService = expandedService === svc.id ? null : svc.id} title={svc.label}><span class="svc-icon">{svc.icon}</span><span class="svc-label">{svc.label}</span></button>
        </div>
      {/each}
    </div>
    <div class="bottom-right"><span class="muted small">{$driftReport ? ($driftReport.drift_rate * 100).toFixed(1) + "% drift" : ""}</span><span class="muted small">{new Date().toLocaleTimeString()}</span></div>
  </div>
</div>

<style>
  :global(*) { box-sizing: border-box; margin: 0; padding: 0; }
  :global(body) { background: transparent !important; overflow: hidden; font-family: system-ui, sans-serif; font-size: 13px; color: #e0e0e0; user-select: none; }
  .frame { width: 100vw; height: 100vh; display: flex; flex-direction: column; background: transparent; pointer-events: none; }
  .frame > * { pointer-events: all; }
  .top-bar { height: 60px; background: rgba(10,10,10,0.92); border-bottom: 1px solid rgba(255,255,255,0.06); display: flex; align-items: center; padding: 0 12px; gap: 12px; backdrop-filter: blur(12px); -webkit-app-region: drag; flex-shrink: 0; }
  .top-left { display: flex; align-items: center; gap: 8px; min-width: 120px; }
  .logo { font-size: 13px; font-weight: 600; color: #1D9E75; letter-spacing: 0.05em; }
  .platform-nav { display: flex; align-items: center; gap: 2px; flex: 1; justify-content: center; }
  .platform-btn { background: none; border: none; color: #aaa; font-size: 12px; padding: 4px 10px; border-radius: 4px; cursor: pointer; transition: color 0.15s; }
  .platform-btn:hover { color: #e0e0e0; }
  .platform-btn.active { color: #1D9E75; }
  .platform-btn.dimmed { color: #333; cursor: default; }
  .top-right { display: flex; align-items: center; gap: 10px; min-width: 120px; justify-content: flex-end; }
  .status-dot { width: 7px; height: 7px; border-radius: 50%; background: #555; }
  .status-dot.green { background: #1D9E75; }
  .status-dot.red { background: #E24B4A; }
  .arduino-dot, .compiler-dot { color: #555; font-size: 14px; cursor: default; }
  .arduino-dot.active { color: #1D9E75; }
  .compiler-dot.active { color: #534AB7; }
  .icon-btn { background: none; border: none; color: #444; font-size: 14px; cursor: pointer; padding: 2px 4px; }
  .icon-btn:hover { color: #e0e0e0; }
  .icon-btn.active { color: #1D9E75; }
  .main-area { flex: 1; display: flex; overflow: hidden; background: transparent; }
  .left-bar { width: 220px; flex-shrink: 0; background: rgba(10,10,10,0.88); border-right: 1px solid rgba(255,255,255,0.05); display: flex; flex-direction: column; backdrop-filter: blur(12px); }
  .left-tabs { display: flex; border-bottom: 1px solid rgba(255,255,255,0.05); }
  .tab-btn { flex: 1; background: none; border: none; color: #444; font-size: 11px; padding: 8px 4px; cursor: pointer; border-bottom: 2px solid transparent; }
  .tab-btn:hover { color: #888; }
  .tab-btn.active { color: #1D9E75; border-bottom-color: #1D9E75; }
  .left-section { flex: 1; overflow-y: auto; padding: 10px; display: flex; flex-direction: column; gap: 8px; }
  .section-header { font-size: 10px; color: #444; font-weight: 600; text-transform: uppercase; letter-spacing: 0.08em; margin-bottom: 4px; }
  .results-feed { display: flex; flex-direction: column; gap: 6px; overflow-y: auto; flex: 1; }
  .result-item { background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.05); border-radius: 6px; padding: 8px; }
  .result-item.pinned { border-color: #1D9E75; }
  .result-header { display: flex; align-items: center; gap: 6px; margin-bottom: 4px; }
  .result-service { font-size: 10px; color: #534AB7; font-weight: 600; }
  .result-ts { font-size: 10px; color: #333; margin-left: auto; }
  .pin-btn { background: none; border: none; color: #444; font-size: 12px; cursor: pointer; padding: 0 2px; }
  .pin-btn:hover { color: #1D9E75; }
  .result-content { font-size: 11px; color: #888; line-height: 1.4; }
  .automation-list { display: flex; flex-direction: column; gap: 6px; margin-bottom: 8px; }
  .automation-item { background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.05); border-radius: 6px; padding: 8px; }
  .automation-name { font-size: 12px; color: #ccc; margin-bottom: 2px; }
  .automation-status { font-size: 10px; color: #555; margin-top: 4px; }
  .automation-status.active { color: #1D9E75; }
  .automation-form { display: flex; flex-direction: column; gap: 6px; }
  .form-label { font-size: 10px; color: #444; text-transform: uppercase; letter-spacing: 0.06em; }
  .field-input { background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08); border-radius: 4px; color: #e0e0e0; padding: 5px 8px; font-size: 12px; width: 100%; }
  .project-list { display: flex; flex-direction: column; gap: 6px; margin-bottom: 8px; }
  .project-item { background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.05); border-radius: 6px; padding: 8px; }
  .project-name { font-size: 12px; color: #ccc; margin-bottom: 2px; }
  .project-form { display: flex; flex-direction: column; gap: 6px; }
  .center { flex: 1; position: relative; background: transparent; pointer-events: none; }
  .center > * { pointer-events: all; }
  .platform-panel { position: absolute; top: 20px; left: 50%; transform: translateX(-50%); width: 480px; background: rgba(15,15,15,0.95); border: 1px solid rgba(255,255,255,0.08); border-radius: 12px; backdrop-filter: blur(16px); }
  .platform-panel-header { display: flex; align-items: center; justify-content: space-between; padding: 12px 16px; border-bottom: 1px solid rgba(255,255,255,0.06); font-size: 13px; color: #1D9E75; font-weight: 500; }
  .platform-panel-body { padding: 16px; }
  .ai-question-float { position: absolute; top: 16px; left: 16px; right: 16px; background: rgba(10,30,20,0.95); border: 1px solid #1D9E75; border-radius: 10px; padding: 14px 18px; backdrop-filter: blur(12px); }
  .aq-label { font-size: 10px; color: #1D9E75; font-weight: 600; text-transform: uppercase; letter-spacing: 0.08em; margin-bottom: 6px; }
  .aq-text { font-size: 14px; color: #e0e0e0; line-height: 1.6; }
  .aq-hint { font-size: 11px; color: #555; margin-top: 6px; }
  .pinned-object { position: absolute; cursor: move; background: rgba(15,15,15,0.92); border: 1px solid rgba(255,255,255,0.1); border-radius: 8px; padding: 10px; max-width: 300px; backdrop-filter: blur(8px); }
  .pinned-image { max-width: 280px; border-radius: 4px; display: block; }
  .pinned-text { font-size: 11px; color: #ccc; line-height: 1.5; }
  .unpin-btn { position: absolute; top: 4px; right: 6px; background: none; border: none; color: #444; font-size: 12px; cursor: pointer; }
  .capture-btn { position: absolute; bottom: 16px; left: 50%; transform: translateX(-50%); background: rgba(15,15,15,0.7); border: 1px solid rgba(255,255,255,0.08); border-radius: 20px; color: #444; padding: 5px 16px; font-size: 11px; cursor: pointer; backdrop-filter: blur(8px); }
  .capture-btn:hover { color: #1D9E75; border-color: #1D9E75; }
  .right-strip { width: 32px; flex-shrink: 0; background: rgba(10,10,10,0.88); border-left: 1px solid rgba(255,255,255,0.05); display: flex; flex-direction: column; align-items: center; backdrop-filter: blur(12px); transition: width 0.25s ease; overflow: hidden; }
  .right-strip.expanded { width: 480px; }
  .strip-collapsed { display: flex; flex-direction: column; align-items: center; padding-top: 16px; gap: 12px; width: 32px; }
  .ai-state-dot { font-size: 14px; cursor: default; }
  .expand-btn { background: none; border: none; color: #444; font-size: 16px; cursor: pointer; padding: 4px; }
  .expand-btn:hover { color: #e0e0e0; }
  .ai-panel { width: 480px; height: 100%; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; padding: 12px; }
  .ai-panel-header { display: flex; align-items: center; gap: 8px; border-bottom: 1px solid rgba(255,255,255,0.05); padding-bottom: 8px; margin-bottom: 4px; }
  .ai-title { font-size: 12px; font-weight: 600; color: #888; text-transform: uppercase; letter-spacing: 0.08em; }
  .ai-state-label { font-size: 11px; flex: 1; }
  .ai-stats { display: flex; gap: 8px; flex-wrap: wrap; }
  .ai-stat { background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.06); border-radius: 6px; padding: 6px 10px; text-align: center; min-width: 60px; }
  .ai-stat.warn.active { border-color: #BA7517; }
  .ai-stat-val { font-size: 18px; font-weight: 600; }
  .ai-stat-lbl { font-size: 9px; color: #555; margin-top: 1px; }
  .four-box { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  .ai-box { background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.06); border-radius: 8px; padding: 10px; display: flex; flex-direction: column; gap: 6px; }
  .ai-box.answering { border-color: #1D9E75; background: rgba(10,30,20,0.6); }
  .box-label { font-size: 10px; color: #555; font-weight: 600; text-transform: uppercase; letter-spacing: 0.06em; display: flex; align-items: center; gap: 6px; }
  .live-dot { color: #1D9E75; font-size: 8px; animation: pulse 1.2s infinite; }
  .answer-badge { font-size: 9px; background: #1D9E75; color: #0f0f0f; border-radius: 3px; padding: 1px 5px; font-weight: 600; }
  textarea { background: rgba(0,0,0,0.3); border: 1px solid rgba(255,255,255,0.08); border-radius: 5px; color: #e0e0e0; padding: 8px; font-size: 12px; resize: vertical; width: 100%; }
  .box-row { display: flex; gap: 6px; }
  .mini-select { background: rgba(0,0,0,0.3); border: 1px solid rgba(255,255,255,0.08); border-radius: 4px; color: #888; padding: 4px 6px; font-size: 11px; flex: 1; }
  .virtue-row { display: flex; flex-wrap: wrap; gap: 4px; }
  .vtag { background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08); border-radius: 12px; color: #555; padding: 2px 8px; font-size: 10px; cursor: pointer; }
  .vtag.active { border-color: #1D9E75; color: #1D9E75; }
  .box-actions { display: flex; gap: 6px; }
  .btn-green { background: #1D9E75; border: none; border-radius: 5px; color: white; padding: 7px 14px; font-size: 12px; cursor: pointer; flex: 1; }
  .btn-green:disabled { background: #2a2a2a; color: #555; cursor: not-allowed; }
  .btn-green.small { padding: 5px 10px; font-size: 11px; flex: none; }
  .btn-abort { background: rgba(226,75,74,0.15); border: 1px solid #E24B4A; border-radius: 5px; color: #E24B4A; padding: 7px 10px; font-size: 13px; cursor: pointer; }
  .btn-abort:hover { background: #E24B4A; color: white; }
  .btn-clarify { background: rgba(83,74,183,0.15); border: 1px solid #534AB7; border-radius: 5px; color: #534AB7; padding: 6px; font-size: 11px; cursor: pointer; }
  .btn-clarify:hover:not(:disabled) { background: #534AB7; color: white; }
  .btn-clarify.answering { border-color: #1D9E75; color: #1D9E75; }
  .btn-clarify.answering:hover:not(:disabled) { background: #1D9E75; color: #0f0f0f; }
  .btn-clarify:disabled { opacity: 0.3; cursor: not-allowed; }
  .err { color: #E24B4A; font-size: 11px; }
  .reasoning-feed { height: 160px; overflow-y: auto; display: flex; flex-direction: column; gap: 2px; }
  .r-line { display: flex; gap: 6px; align-items: flex-start; padding: 2px 0; border-bottom: 1px solid rgba(255,255,255,0.03); font-size: 11px; }
  .r-ts { color: #2a2a2a; font-size: 9px; min-width: 50px; }
  .r-text { color: #888; line-height: 1.4; }
  .response-feed { height: 160px; overflow-y: auto; }
  .response-text { font-size: 12px; color: #ccc; line-height: 1.7; white-space: pre-wrap; }
  .streaming { color: #1D9E75; font-size: 10px; }
  .sources { margin-top: 8px; display: flex; flex-wrap: wrap; gap: 4px; }
  .source { background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08); border-radius: 3px; padding: 1px 6px; font-size: 10px; color: #555; }
  .ai-resolutions { display: flex; flex-direction: column; gap: 4px; }
  .res-row { display: flex; gap: 8px; align-items: center; padding: 5px 0; border-bottom: 1px solid rgba(255,255,255,0.04); font-size: 11px; }
  .res-row.clickable { cursor: pointer; }
  .res-row.clickable:hover { background: rgba(255,255,255,0.03); }
  .res-out { font-weight: 600; min-width: 50px; }
  .res-utt { flex: 1; color: #888; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
  .res-time { color: #333; font-size: 10px; }
  .bottom-bar { height: 66px; flex-shrink: 0; background: rgba(10,10,10,0.92); border-top: 1px solid rgba(255,255,255,0.06); display: flex; align-items: center; padding: 0 12px; gap: 12px; backdrop-filter: blur(12px); }
  .service-strip { display: flex; gap: 4px; flex: 1; }
  .svc-wrap { position: relative; }
  .svc-btn { background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.06); border-radius: 6px; color: #444; padding: 4px 10px; font-size: 11px; cursor: pointer; display: flex; align-items: center; gap: 4px; transition: all 0.15s; }
  .svc-btn:hover { border-color: rgba(255,255,255,0.15); color: #888; }
  .svc-btn.active { color: #1D9E75; border-color: rgba(29,158,117,0.3); }
  .svc-btn.error { color: #E24B4A; border-color: rgba(226,75,74,0.3); }
  .svc-icon { font-size: 12px; }
  .svc-label { font-size: 10px; }
  .svc-card { position: absolute; bottom: 48px; left: 0; width: 200px; background: rgba(15,15,15,0.96); border: 1px solid rgba(255,255,255,0.08); border-radius: 8px; padding: 10px; backdrop-filter: blur(12px); z-index: 100; }
  .svc-card-header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; font-size: 11px; color: #888; }
  .svc-ok { font-size: 11px; color: #1D9E75; }
  .svc-error { font-size: 11px; color: #E24B4A; }
  .svc-detail { font-size: 11px; color: #555; margin-top: 4px; }
  .bottom-right { display: flex; gap: 12px; align-items: center; }
  .pulse { animation: pulse 1.2s ease-in-out infinite; }
  @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.2; } }
  .overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.85); display: flex; align-items: center; justify-content: center; z-index: 200; }
  .token-card { background: rgba(15,15,15,0.98); border: 1px solid rgba(255,255,255,0.1); border-radius: 12px; padding: 24px; max-width: 420px; width: 90%; display: flex; flex-direction: column; gap: 10px; }
  .token-card h2 { color: #1D9E75; font-size: 16px; }
  .token-card p { color: #888; font-size: 13px; line-height: 1.6; }
  .token-input { background: rgba(0,0,0,0.4); border: 1px solid rgba(255,255,255,0.1); border-radius: 6px; color: #e0e0e0; padding: 10px; font-size: 13px; width: 100%; }
  .close-btn { background: none; border: none; color: #555; font-size: 14px; cursor: pointer; padding: 0 4px; }
  .close-btn:hover { color: #e0e0e0; }
  .muted { color: #999; }
  .small { font-size: 11px; }
  .hint { font-size: 10px; color: #333; margin-left: auto; }
  .empty { color: #333; font-size: 12px; }
  .error { color: #E24B4A !important; }
  .no-drag { -webkit-app-region: no-drag; }
  :global(::-webkit-scrollbar) { width: 4px; }
  :global(::-webkit-scrollbar-track) { background: transparent; }
  :global(::-webkit-scrollbar-thumb) { background: rgba(255,255,255,0.08); border-radius: 2px; }
</style>
