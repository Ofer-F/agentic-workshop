"use strict";

// Agent metadata: the orchestrator plus the five skills, in pipeline order.
const ORCHESTRATOR = { id: "orchestrator", name: "Orchestrator", role: "planning & delegation" };
const SKILLS = [
  { id: "ideator", name: "Ideator", role: "research brief" },
  { id: "librarian", name: "Librarian", role: "literature review" },
  { id: "analysis", name: "Analyst", role: "results + figures" },
  { id: "results_insights", name: "Insights", role: "interpretation" },
  { id: "paper_writing", name: "Writer", role: "final paper" },
];
const ALL_AGENTS = [ORCHESTRATOR, ...SKILLS];
const AGENT_NAME = Object.fromEntries(ALL_AGENTS.map((a) => [a.id, a.name]));
const SKILL_IDS = new Set(SKILLS.map((s) => s.id));

const $ = (sel) => document.querySelector(sel);
const goalEl = $("#goal");
const runBtn = $("#run");
const runLabel = runBtn.querySelector(".run-label");
const spinner = runBtn.querySelector(".spinner");
const streamEl = $("#stream");
const statusEl = $("#activity-status");
const pipelineEl = $("#pipeline");
const fileListEl = $("#file-list");
const viewerEl = $("#viewer");
const answerPanel = $("#answer-panel");
const answerBody = $("#answer-body");

let source = null;
let running = false;
let selectedFile = null;
let pollTimer = null;

// ---------------------------------------------------------------------------
// Pipeline tracker
// ---------------------------------------------------------------------------

function buildPipeline() {
  pipelineEl.innerHTML = "";
  for (const a of ALL_AGENTS) {
    const el = document.createElement("div");
    el.className = "step";
    el.id = `step-${a.id}`;
    el.style.setProperty("--c", `var(--ag-${a.id})`);
    el.innerHTML = `
      <span class="dot"></span>
      <div>
        <div class="step-name">${a.name}</div>
        <div class="step-role">${a.role}</div>
      </div>`;
    pipelineEl.appendChild(el);
  }
}

function setStep(id, state) {
  const el = document.getElementById(`step-${id}`);
  if (!el) return;
  el.classList.remove("active", "done");
  if (state) el.classList.add(state);
}

function resetPipeline() {
  for (const a of ALL_AGENTS) setStep(a.id, null);
}

// ---------------------------------------------------------------------------
// Activity stream rendering
// ---------------------------------------------------------------------------

function clearStream() {
  streamEl.innerHTML = "";
}

function badge(agentId) {
  return `<span class="badge" style="--c: var(--ag-${agentId})">${AGENT_NAME[agentId] || agentId}</span>`;
}

function addEvent({ accent, headHtml, bodyHtml }) {
  const card = document.createElement("div");
  card.className = "event";
  if (accent) card.style.setProperty("--c", `var(--ag-${accent})`);
  card.innerHTML = `<div class="ev-head">${headHtml}</div>${bodyHtml || ""}`;
  streamEl.appendChild(card);
  streamEl.scrollTop = streamEl.scrollHeight;
  return card;
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
  );
}

function codeBlock(text) {
  return `<pre class="code">${escapeHtml(text)}</pre>`;
}

function collapsible(summary, innerHtml, open = false) {
  return `<details ${open ? "open" : ""}><summary>${escapeHtml(summary)}</summary>${innerHtml}</details>`;
}

function renderEvent(ev) {
  const agent = ev.agent || "orchestrator";

  switch (ev.type) {
    case "start":
      addEvent({
        accent: "orchestrator",
        headHtml: `${badge("orchestrator")}<span class="ev-type">goal received</span>`,
        bodyHtml: `<div class="ev-body">${escapeHtml(ev.goal)}</div>`,
      });
      break;

    case "agent_start":
      // A skill sub-agent has begun working on its brief.
      if (agent !== "orchestrator") {
        addEvent({
          accent: agent,
          headHtml: `${badge(agent)}<span class="ev-type">started</span>`,
          bodyHtml: ev.input ? collapsible("brief", codeBlock(ev.input)) : "",
        });
      }
      break;

    case "thinking":
      addEvent({
        accent: agent,
        headHtml: `${badge(agent)}<span class="ev-type">reasoning</span>`,
        bodyHtml: `<div class="ev-body markdown">${marked.parse(ev.content || "")}</div>`,
      });
      break;

    case "tool_call": {
      const isDelegation = agent === "orchestrator" && SKILL_IDS.has(ev.tool);
      if (isDelegation) {
        setStep(ev.tool, "active");
        const brief = ev.args && ev.args.brief ? ev.args.brief : "";
        addEvent({
          accent: ev.tool,
          headHtml: `${badge("orchestrator")}<span class="ev-type">delegates to</span>${badge(ev.tool)}`,
          bodyHtml: brief ? `<div class="ev-body">${escapeHtml(brief)}</div>` : "",
        });
      } else {
        const args = ev.args && Object.keys(ev.args).length
          ? collapsible("arguments", codeBlock(JSON.stringify(ev.args, null, 2)))
          : "";
        addEvent({
          accent: agent,
          headHtml: `${badge(agent)}<span class="ev-type">calls</span><span class="ev-tool">${escapeHtml(ev.tool)}()</span>`,
          bodyHtml: args,
        });
      }
      break;
    }

    case "tool_result": {
      const isDelegation = agent === "orchestrator" && SKILL_IDS.has(ev.tool);
      if (isDelegation) {
        setStep(ev.tool, "done");
        refreshWorkspace();
      } else {
        const result = ev.result || "";
        addEvent({
          accent: agent,
          headHtml: `${badge(agent)}<span class="ev-type">result from</span><span class="ev-tool">${escapeHtml(ev.tool)}</span>`,
          bodyHtml: collapsible("output", codeBlock(result)),
        });
        refreshWorkspace();
      }
      break;
    }

    case "agent_final":
      if (agent !== "orchestrator") {
        addEvent({
          accent: agent,
          headHtml: `${badge(agent)}<span class="ev-type">done</span>`,
          bodyHtml: `<div class="ev-body markdown">${marked.parse(ev.content || "")}</div>`,
        });
      }
      break;

    case "done":
      finish(ev.content);
      break;

    case "error":
      addEvent({
        accent: "orchestrator",
        headHtml: `${badge(agent)}<span class="ev-type" style="color: var(--err)">error</span>`,
        bodyHtml:
          `<div class="ev-body" style="color: var(--err)">${escapeHtml(ev.message)}</div>` +
          (ev.detail ? collapsible("traceback", codeBlock(ev.detail)) : ""),
      });
      stopRun("error");
      break;
  }
}

// ---------------------------------------------------------------------------
// Run lifecycle
// ---------------------------------------------------------------------------

function startRun() {
  const goal = goalEl.value.trim();
  if (!goal || running) return;

  running = true;
  runBtn.disabled = true;
  runLabel.textContent = "Researching\u2026";
  spinner.hidden = false;
  statusEl.textContent = "running";
  answerPanel.hidden = true;
  clearStream();
  resetPipeline();
  setStep("orchestrator", "active");

  source = new EventSource(`/api/run?goal=${encodeURIComponent(goal)}`);
  source.onmessage = (e) => {
    let ev;
    try { ev = JSON.parse(e.data); } catch { return; }
    renderEvent(ev);
  };
  source.onerror = () => {
    // Stream closed (normal at end of run, or a transport error).
    if (running) stopRun("done");
  };
}

function finish(answer) {
  setStep("orchestrator", "done");
  if (answer && answer.trim()) {
    answerBody.innerHTML = marked.parse(answer);
    answerPanel.hidden = false;
    answerPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
  stopRun("complete");
  refreshWorkspace();
}

function stopRun(statusText) {
  running = false;
  runBtn.disabled = false;
  runLabel.textContent = "Start research";
  spinner.hidden = true;
  statusEl.textContent = statusText || "idle";
  if (source) { source.close(); source = null; }
  // Any still-active step is no longer running.
  for (const a of ALL_AGENTS) {
    const el = document.getElementById(`step-${a.id}`);
    if (el && el.classList.contains("active")) el.classList.remove("active");
  }
}

// ---------------------------------------------------------------------------
// Workspace browser
// ---------------------------------------------------------------------------

const FILE_ICONS = { markdown: "\u{1F4C4}", json: "{ }", image: "\u{1F5BC}", text: "\u{1F4DD}", binary: "\u{1F4E6}" };

async function refreshWorkspace() {
  try {
    const res = await fetch("/api/workspace");
    const data = await res.json();
    renderFileList(data.files || []);
  } catch (_) { /* ignore transient errors */ }
}

function fmtSize(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

function renderFileList(files) {
  if (!files.length) {
    fileListEl.innerHTML = `<li class="empty">No artifacts yet.</li>`;
    return;
  }
  fileListEl.innerHTML = "";
  for (const f of files) {
    const li = document.createElement("li");
    const chip = document.createElement("div");
    chip.className = "file-chip" + (f.path === selectedFile ? " selected" : "");
    chip.innerHTML = `<span class="ficon">${FILE_ICONS[f.kind] || FILE_ICONS.binary}</span><span>${escapeHtml(f.path)}</span><span class="fsize">${fmtSize(f.size)}</span>`;
    chip.addEventListener("click", () => openFile(f));
    li.appendChild(chip);
    fileListEl.appendChild(li);
  }
}

async function openFile(f) {
  selectedFile = f.path;
  renderFileList(await (await fetch("/api/workspace")).json().then((d) => d.files || []));

  if (f.kind === "image") {
    viewerEl.innerHTML = `<img src="/api/workspace/raw?path=${encodeURIComponent(f.path)}&t=${Date.now()}" alt="${escapeHtml(f.path)}" />`;
    return;
  }
  if (f.kind === "binary") {
    viewerEl.innerHTML = `<div class="empty">Binary file &mdash; <a href="/api/workspace/raw?path=${encodeURIComponent(f.path)}" target="_blank">download</a>.</div>`;
    return;
  }

  viewerEl.innerHTML = `<div class="empty">Loading\u2026</div>`;
  try {
    const data = await (await fetch(`/api/workspace/file?path=${encodeURIComponent(f.path)}`)).json();
    if (data.error) { viewerEl.innerHTML = `<div class="empty">${escapeHtml(data.error)}</div>`; return; }
    if (data.kind === "markdown") {
      viewerEl.innerHTML = `<div class="markdown">${marked.parse(data.content || "")}</div>`;
    } else if (data.kind === "json") {
      let pretty = data.content;
      try { pretty = JSON.stringify(JSON.parse(data.content), null, 2); } catch (_) {}
      viewerEl.innerHTML = `<pre>${escapeHtml(pretty)}</pre>`;
    } else {
      viewerEl.innerHTML = `<pre>${escapeHtml(data.content || "")}</pre>`;
    }
  } catch (e) {
    viewerEl.innerHTML = `<div class="empty">Could not load file.</div>`;
  }
}

// ---------------------------------------------------------------------------
// Wire up
// ---------------------------------------------------------------------------

runBtn.addEventListener("click", startRun);
goalEl.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key === "Enter") startRun();
});
$("#refresh").addEventListener("click", refreshWorkspace);

marked.setOptions({ breaks: true, gfm: true });
buildPipeline();
refreshWorkspace();
