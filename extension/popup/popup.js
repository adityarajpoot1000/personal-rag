const statusEl = document.getElementById("status");

async function checkServer() {
  statusEl.className = "";
  statusEl.textContent = "Checking…";
  try {
    const r = await fetch("http://localhost:8765/health");
    if (r.ok) {
      const d = await r.json();
      statusEl.className = "ok";
      statusEl.textContent = `Server online — ${d.chunks_stored ?? "?"} chunks stored`;
    } else {
      throw new Error(`HTTP ${r.status}`);
    }
  } catch (e) {
    statusEl.className = "err";
    statusEl.textContent = `Server offline — start ingest_server.py`;
  }
}

document.getElementById("check").addEventListener("click", checkServer);
checkServer();
