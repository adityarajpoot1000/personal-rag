const API = "http://localhost:8765";

// ── Tab switching ───────────────────────────────────────────────
const tabs  = document.querySelectorAll(".tab");
const pages = document.querySelectorAll(".page");

tabs.forEach(tab => {
  tab.addEventListener("click", () => {
    const target = tab.dataset.page;
    tabs.forEach(t  => t.classList.toggle("active",  t.dataset.page === target));
    pages.forEach(p => p.classList.toggle("active", p.id === `page-${target}`));
    if (target === "config"  && !configLoaded)  loadConfig();
    if (target === "prompts" && !promptsLoaded) loadPrompts();
    if (target === "history")                   loadHistory();
  });
});

// ── Toast ───────────────────────────────────────────────────────
const toastEl = document.getElementById("toast");
let toastTimer;
function toast(msg, type = "") {
  toastEl.textContent = msg;
  toastEl.className   = `toast show ${type}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toastEl.className = "toast"; }, 2500);
}

// ── Status bar ──────────────────────────────────────────────────
const dotEl    = document.getElementById("status-dot");
const textEl   = document.getElementById("status-text");
const chunksEl = document.getElementById("status-chunks");

async function pollStatus() {
  try {
    const r = await fetch(`${API}/health`);
    if (!r.ok) throw new Error();
    const d = await r.json();
    dotEl.className    = "ok";
    textEl.textContent = "Server online";
    chunksEl.textContent = `${d.chunks_stored.toLocaleString()} chunks`;
  } catch {
    dotEl.className    = "err";
    textEl.textContent = "Server offline";
    chunksEl.textContent = "";
  }
}
pollStatus();
setInterval(pollStatus, 15000);

// ── SEARCH tab ──────────────────────────────────────────────────
const searchInput   = document.getElementById("search-input");
const searchBtn     = document.getElementById("search-btn");
const stopBtn       = document.getElementById("stop-btn");
const searchSpinner = document.getElementById("search-spinner");
const summaryBox    = document.getElementById("summary-box");
const citationsEl   = document.getElementById("citations");

let searchAbortController = null;

function setSearching(active) {
  searchBtn.style.display = active ? "none" : "";
  stopBtn.style.display   = active ? "" : "none";
  searchSpinner.style.display = active ? "block" : "none";
  searchInput.disabled = active;
}

stopBtn.addEventListener("click", () => {
  if (searchAbortController) {
    searchAbortController.abort();
    searchAbortController = null;
  }
});

// ── Progress steps UI ────────────────────────────────────────
const progressEl = document.getElementById("search-progress");

function showProgress(steps) {
  progressEl.innerHTML = steps.map(s =>
    `<div class="progress-step ${s.done ? "done" : s.active ? "active" : ""}">${escHtml(s.label)}</div>`
  ).join("");
  progressEl.style.display = "block";
}

function hideProgress() {
  progressEl.style.display = "none";
  progressEl.innerHTML = "";
}

async function doSearch() {
  const q = searchInput.value.trim();
  if (!q) return;

  setSearching(true);
  summaryBox.style.display  = "none";
  citationsEl.style.display = "none";
  citationsEl.innerHTML     = "";
  shPanel.style.display     = "none";
  hideProgress();

  searchAbortController = new AbortController();

  // progress state
  const steps = [
    { key: "expanding",  label: "Expanding query…" },
    { key: "retrieving", label: "Retrieving chunks…" },
    { key: "reranking",  label: "Reranking…" },
    { key: "generating", label: "Generating answer…" },
  ];
  let currentStep = 0;

  function updateSteps(activeKey, labels = {}) {
    const rendered = steps.map((s, i) => {
      const lbl = labels[s.key] || s.label;
      if (i < currentStep) return { label: lbl, done: true, active: false };
      if (s.key === activeKey) return { label: lbl, done: false, active: true };
      return { label: lbl, done: false, active: false };
    });
    showProgress(rendered);
  }

  updateSteps("expanding");

  try {
    const r = await fetch(`${API}/search`, {
      method:  "POST",
      headers: { "Content-Type": "application/json" },
      body:    JSON.stringify({ query: q }),
      signal:  searchAbortController.signal,
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);

    const reader  = r.body.getReader();
    const decoder = new TextDecoder();
    let   buf     = "";
    const stepLabels = {};

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });

      const lines = buf.split("\n");
      buf = lines.pop();

      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        let evt;
        try { evt = JSON.parse(line.slice(6)); } catch { continue; }

        if (evt.step === "expanded") {
          stepLabels["expanding"] = `Expanded → ${evt.queries.length} queries`;
          currentStep = 1;
          updateSteps("retrieving", stepLabels);
        } else if (evt.step === "retrieved") {
          stepLabels["retrieving"] = `Retrieved ${evt.count} chunks`;
          currentStep = 2;
          updateSteps("reranking", stepLabels);
        } else if (evt.step === "reranked") {
          stepLabels["reranking"] = `Kept ${evt.count} after reranking`;
          currentStep = 3;
          updateSteps("generating", stepLabels);
        } else if (evt.step === "done") {
          hideProgress();
          summaryBox.textContent   = evt.summary || "No summary returned.";
          summaryBox.style.display = "block";
          shAddEntry(q, evt.summary || "");

          citationsEl.innerHTML = "";
          if (evt.chunks && evt.chunks.length > 0) {
            evt.chunks.forEach(c => {
              const div = document.createElement("div");
              div.className = "citation";
              const pairLabel = c.pair_index != null ? `pair ${c.pair_index}` : "";
              const titleText = c.title ? c.title.slice(0, 60) : "Conversation";
              const safeUrl   = (() => { try { return new URL(c.url).href; } catch { return ""; } })();
              const linkHtml  = safeUrl
                ? `<a href="${safeUrl}" target="_blank" rel="noopener noreferrer">${titleText}</a>`
                : titleText;
              div.innerHTML = `
                <div class="citation-num">${c.index}</div>
                <div class="citation-body">
                  <div class="citation-title">${linkHtml}</div>
                  <div class="citation-score">score ${c.score} ${pairLabel ? "· " + pairLabel : ""}</div>
                  <div class="citation-preview">${escHtml(c.user_text || "")}</div>
                </div>`;
              citationsEl.appendChild(div);
            });
            citationsEl.style.display = "flex";
          }
        } else if (evt.step === "error") {
          hideProgress();
          summaryBox.textContent   = `Error: ${evt.msg}`;
          summaryBox.style.display = "block";
        }
      }
    }
  } catch (e) {
    hideProgress();
    if (e.name === "AbortError") {
      summaryBox.textContent   = "Search stopped.";
      summaryBox.style.display = "block";
    } else {
      summaryBox.textContent   = `Error: ${e.message}. Is the server running?`;
      summaryBox.style.display = "block";
    }
  } finally {
    searchAbortController = null;
    setSearching(false);
    if (summaryBox.style.display === "none") shPanel.style.display = "";
  }
}

searchBtn.addEventListener("click", doSearch);
searchInput.addEventListener("keydown", e => { if (e.key === "Enter") doSearch(); });

// ── Search history (localStorage) ───────────────────────────
const SH_KEY     = "rag_search_history";
const SH_MAX     = 30;
const shPanel    = document.getElementById("search-history-panel");
const shList     = document.getElementById("search-history-list");
const shToggle   = document.getElementById("search-history-toggle");
const shHeader   = document.getElementById("search-history-header");
const shClearBtn = document.getElementById("clear-search-history");
let shOpen = true;

function shLoad() {
  try { return JSON.parse(localStorage.getItem(SH_KEY) || "[]"); } catch { return []; }
}

function shSave(items) {
  localStorage.setItem(SH_KEY, JSON.stringify(items));
}

function shAddEntry(query, summary) {
  const items = shLoad();
  // remove duplicate query if present
  const filtered = items.filter(i => i.query.toLowerCase() !== query.toLowerCase());
  filtered.unshift({
    query,
    summary: summary || "",
    ts: Date.now(),
  });
  shSave(filtered.slice(0, SH_MAX));
  shRender();
}

function shRender() {
  const items = shLoad();
  shList.innerHTML = "";

  if (items.length === 0) {
    shList.innerHTML = '<div style="padding:10px;font-size:11px;color:var(--text-dim);text-align:center;">No searches yet</div>';
    return;
  }

  items.forEach(item => {
    const div = document.createElement("div");
    div.className = "sh-item";

    const ago = shTimeAgo(item.ts);
    div.innerHTML = `
      <div class="sh-query">${escHtml(item.query)}</div>
      ${item.summary ? `<div class="sh-summary">${escHtml(item.summary)}</div>` : ""}
      <div class="sh-meta">${ago}</div>`;

    div.addEventListener("click", () => {
      searchInput.value = item.query;
      // restore stored result inline
      summaryBox.textContent   = item.summary || "";
      summaryBox.style.display = item.summary ? "block" : "none";
      citationsEl.innerHTML    = "";
      citationsEl.style.display = "none";
      shPanel.style.display    = "none";
    });

    shList.appendChild(div);
  });
}

function shTimeAgo(ts) {
  const sec = Math.floor((Date.now() - ts) / 1000);
  if (sec < 60)   return "just now";
  if (sec < 3600) return `${Math.floor(sec / 60)}m ago`;
  if (sec < 86400) return `${Math.floor(sec / 3600)}h ago`;
  return `${Math.floor(sec / 86400)}d ago`;
}

shHeader.addEventListener("click", e => {
  if (e.target === shClearBtn) return;
  shOpen = !shOpen;
  shList.style.display   = shOpen ? "" : "none";
  shToggle.textContent   = shOpen ? "▲" : "▼";
});

shClearBtn.addEventListener("click", e => {
  e.stopPropagation();
  shSave([]);
  shRender();
  toast("History cleared");
});

shRender();

// ── CONFIG tab ──────────────────────────────────────────────────
let configLoaded  = false;
let configOriginal = {};

const configContent = document.getElementById("config-content");
const configLoading = document.getElementById("config-loading");
const configBtnRow  = document.getElementById("config-btn-row");

const CONFIG_GROUPS = [
  { label: "Groq (Cloud Generator)",  keys: ["GROQ_API_KEY", "GROQ_MODEL"] },
  { label: "Local Models (Ollama)", keys: ["OLLAMA_SUMMARIZE_MODEL", "OLLAMA_QUERY_EXPAND_MODEL", "OLLAMA_HOST", "OLLAMA_EMBED_MODEL", "RERANK_MODEL"] },
  { label: "Other API Keys",  keys: ["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY"] },
  { label: "Qdrant",    keys: ["QDRANT_HOST", "QDRANT_PORT", "COLLECTION_NAME", "VECTOR_SIZE"] },
  { label: "Ingestion", keys: ["BATCH_SIZE", "SENT_WINDOW", "SENT_OVERLAP"] },
  { label: "MongoDB",   keys: ["MONGO_URI", "MONGO_DB", "MONGO_COLLECTION"] },
  { label: "Retrieval", keys: ["TOP_K_RETRIEVE", "TOP_K_RERANK", "NUM_QUERY_VARIANTS", "TOTAL_CONTEXT_BUDGET"] },
  { label: "Summarizer",keys: ["SUMMARIZER_NUM_PREDICT"] },
];

async function loadConfig() {
  configLoaded = false;
  configLoading.style.display = "block";
  configContent.style.display = "none";
  configBtnRow.style.display  = "none";
  configContent.innerHTML     = "";

  try {
    const r = await fetch(`${API}/config`);
    if (!r.ok) throw new Error();
    const data = await r.json();
    configOriginal = data;

    CONFIG_GROUPS.forEach(group => {
      const groupEl = document.createElement("div");
      groupEl.className = "config-group";
      groupEl.innerHTML = `<div class="config-group-title">${group.label}</div>`;

      group.keys.forEach(key => {
        const meta = data[key];
        if (!meta) return;
        const isSecret = meta.type === "secret";
        const row = document.createElement("div");
        row.className = "config-row";

        const inputHtml = isSecret
          ? `<div class="config-input secret-row">
               <input type="password" id="cfg-${key}" data-key="${key}" value="${escAttr(meta.value)}" autocomplete="new-password">
               <button class="toggle-secret" data-for="cfg-${key}" title="Show/hide">👁</button>
             </div>`
          : `<div class="config-input">
               <input type="text" id="cfg-${key}" data-key="${key}" value="${escAttr(String(meta.value))}">
             </div>`;

        row.innerHTML = `
          <div class="config-label">${key}</div>
          <div class="config-desc">${escHtml(meta.desc)}</div>
          ${inputHtml}`;
        groupEl.appendChild(row);
      });

      configContent.appendChild(groupEl);
    });

    // Toggle secret visibility
    configContent.querySelectorAll(".toggle-secret").forEach(btn => {
      btn.addEventListener("click", () => {
        const inp = document.getElementById(btn.dataset.for);
        inp.type = inp.type === "password" ? "text" : "password";
      });
    });

    configLoading.style.display = "none";
    configContent.style.display = "flex";
    configBtnRow.style.display  = "flex";
    configLoaded = true;
  } catch {
    configLoading.textContent = "Failed to load config. Is the server running?";
  }
}

document.getElementById("config-save-btn").addEventListener("click", async () => {
  const inputs  = configContent.querySelectorAll("input[data-key]");
  const updates = {};
  inputs.forEach(inp => { updates[inp.dataset.key] = inp.value; });

  try {
    const r = await fetch(`${API}/config`, {
      method:  "POST",
      headers: { "Content-Type": "application/json" },
      body:    JSON.stringify({ updates }),
    });
    if (!r.ok) throw new Error();
    toast("Config saved", "ok");
  } catch {
    toast("Save failed", "err");
  }
});

document.getElementById("config-reset-btn").addEventListener("click", () => {
  const inputs = configContent.querySelectorAll("input[data-key]");
  inputs.forEach(inp => {
    const orig = configOriginal[inp.dataset.key];
    if (orig) inp.value = String(orig.value);
  });
  toast("Changes discarded");
});

// ── PROMPTS tab ─────────────────────────────────────────────────
let promptsLoaded   = false;
let promptsOriginal = {};

const promptsContent = document.getElementById("prompts-content");
const promptsLoading = document.getElementById("prompts-loading");
const promptsBtnRow  = document.getElementById("prompts-btn-row");

const PROMPT_META = {
  QUERY_EXPANDER_PROMPT: "Instructs the model to generate query variants. Use {n} for count and {query} for the user's query.",
  SUMMARIZE_PROMPT:      "Instructs the model to summarize retrieved chunks. Use {query} and {chunks} as placeholders.",
};

async function loadPrompts() {
  promptsLoaded = false;
  promptsLoading.style.display = "block";
  promptsContent.style.display = "none";
  promptsBtnRow.style.display  = "none";
  promptsContent.innerHTML     = "";

  try {
    const r = await fetch(`${API}/prompts`);
    if (!r.ok) throw new Error();
    const data = await r.json();
    promptsOriginal = data;

    Object.entries(data).forEach(([key, value]) => {
      const block = document.createElement("div");
      block.className = "prompt-block";
      block.innerHTML = `
        <div class="prompt-header">${key}</div>
        <div class="prompt-desc">${escHtml(PROMPT_META[key] || "")}</div>
        <textarea id="prompt-${key}" data-key="${key}">${escHtml(value)}</textarea>`;
      promptsContent.appendChild(block);
    });

    promptsLoading.style.display = "none";
    promptsContent.style.display = "flex";
    promptsBtnRow.style.display  = "flex";
    promptsLoaded = true;
  } catch {
    promptsLoading.textContent = "Failed to load prompts. Is the server running?";
  }
}

document.getElementById("prompts-save-btn").addEventListener("click", async () => {
  const textareas = promptsContent.querySelectorAll("textarea[data-key]");
  const updates   = {};
  textareas.forEach(ta => { updates[ta.dataset.key] = ta.value; });

  try {
    const r = await fetch(`${API}/prompts`, {
      method:  "POST",
      headers: { "Content-Type": "application/json" },
      body:    JSON.stringify({ updates }),
    });
    if (!r.ok) throw new Error();
    toast("Prompts saved", "ok");
  } catch {
    toast("Save failed", "err");
  }
});

document.getElementById("prompts-reset-btn").addEventListener("click", () => {
  const textareas = promptsContent.querySelectorAll("textarea[data-key]");
  textareas.forEach(ta => { ta.value = promptsOriginal[ta.dataset.key] || ""; });
  toast("Changes discarded");
});

// ── HISTORY tab ─────────────────────────────────────────────────
const historyList  = document.getElementById("history-list");
const historyEmpty = document.getElementById("history-empty");

async function loadHistory() {
  historyList.innerHTML  = "";
  historyEmpty.style.display = "none";

  try {
    const r = await fetch(`${API}/history?limit=30`);
    if (!r.ok) throw new Error();
    const d = await r.json();
    const items = d.history || [];

    if (items.length === 0) {
      historyEmpty.style.display = "block";
      return;
    }

    items.forEach(item => {
      const div  = document.createElement("div");
      div.className = "history-item";

      const title   = item.title || "Untitled";
      const source  = item.source || "";
      const date    = item.exported_at ? new Date(item.exported_at).toLocaleDateString() : "";
      const pair    = item.pair_index != null ? `pair ${item.pair_index}/${item.total_pairs ?? "?"}` : "";
      const safeUrl  = (() => { try { return new URL(item.url).href; } catch { return ""; } })();
      const linkHtml = safeUrl
        ? `<a href="${safeUrl}" target="_blank" rel="noopener noreferrer">${escHtml(title.slice(0, 70))}</a>`
        : escHtml(title.slice(0, 70));

      div.innerHTML = `
        <div class="history-title">${linkHtml}</div>
        <div class="history-meta">
          ${source ? `<span class="badge">${escHtml(source)}</span>` : ""}
          ${pair   ? `<span>${escHtml(pair)}</span>`                 : ""}
          ${date   ? `<span>${escHtml(date)}</span>`                 : ""}
        </div>`;
      historyList.appendChild(div);
    });
  } catch {
    historyEmpty.textContent   = "Failed to load history. Is the server running?";
    historyEmpty.style.display = "block";
  }
}

document.getElementById("history-refresh-btn").addEventListener("click", loadHistory);

// ── SERVICES panel ──────────────────────────────────────────────
const servicesPanel  = document.getElementById("services-panel");
const servicesList   = document.getElementById("services-list");
const servicesToggle = document.getElementById("services-toggle");
let servicesPanelOpen = false;

document.getElementById("statusbar").addEventListener("click", () => {
  servicesPanelOpen = !servicesPanelOpen;
  servicesPanel.style.display = servicesPanelOpen ? "flex" : "none";
  servicesToggle.textContent  = servicesPanelOpen ? "Services ▼" : "Services ▲";
  if (servicesPanelOpen) loadServices();
});

const SERVICE_KEYS = ["fastapi", "qdrant", "mongodb", "ollama"];

async function loadServices() {
  servicesList.innerHTML = '<span style="font-size:11px;color:var(--text-dim);">Checking…</span>';
  try {
    const r = await fetch(`${API}/services`);
    if (!r.ok) throw new Error();
    const data = await r.json();
    servicesList.innerHTML = "";

    SERVICE_KEYS.forEach(key => {
      const svc = data[key];
      if (!svc) return;
      const row = document.createElement("div");
      row.className = "service-row";

      const canRestart = true;
      row.innerHTML = `
        <div class="service-dot ${svc.ok ? "ok" : "err"}"></div>
        <span class="service-name">${svc.label}</span>
        <span class="service-port">:${svc.port}</span>
        ${canRestart ? `<button class="restart-btn" data-svc="${key}">Restart</button>` : ""}`;
      servicesList.appendChild(row);
    });

    servicesList.querySelectorAll(".restart-btn").forEach(btn => {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        btn.textContent = "…";
        try {
          const r = await fetch(`${API}/restart/${btn.dataset.svc}`, { method: "POST" });
          if (!r.ok) throw new Error((await r.json()).detail);
          toast(`${btn.dataset.svc} restarted`, "ok");
          setTimeout(loadServices, 2000);
        } catch (e) {
          toast(`Failed: ${e.message}`, "err");
          btn.disabled = false;
          btn.textContent = "Restart";
        }
      });
    });
  } catch {
    servicesList.innerHTML = '<span style="font-size:11px;color:var(--red);">Could not reach server</span>';
  }
}

// ── Helpers ─────────────────────────────────────────────────────
function escHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function escAttr(str) {
  return String(str).replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}
