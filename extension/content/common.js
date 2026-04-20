// Shared utilities for all content scripts

const RAG_SERVER = "http://localhost:8765";

async function sha256(str) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(str));
  return Array.from(new Uint8Array(buf)).map(b => b.toString(16).padStart(2, "0")).join("");
}

// Hash includes both user and assistant text so regenerated answers create distinct chunks
async function makeHash(source, title, pairIndex, userText, assistantText) {
  const key = `${source}|${title}|${pairIndex}|${userText.slice(0, 120)}|${assistantText.slice(0, 120)}`;
  return sha256(key);
}

async function chunkExists(hash) {
  try {
    const r = await fetch(`${RAG_SERVER}/exists/${hash}`);
    if (!r.ok) return false;
    const { exists } = await r.json();
    return exists;
  } catch {
    return false;
  }
}

async function sendChunk(chunk) {
  try {
    const r = await fetch(`${RAG_SERVER}/ingest`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(chunk),
    });
    return r.ok;
  } catch (e) {
    console.warn("[RAG] Failed to send chunk:", e);
    return false;
  }
}

function extractText(el) {
  if (!el) return "";
  const clone = el.cloneNode(true);
  // Select only <pre> elements (not their <code> children) to avoid double-processing
  clone.querySelectorAll("pre").forEach(pre => {
    const code = pre.querySelector("code");
    const lang = code?.className?.match(/language-(\w+)/)?.[1] || "";
    const text = (code || pre).textContent || "";
    pre.replaceWith(document.createTextNode(`\n\`\`\`${lang}\n${text.trim()}\n\`\`\`\n`));
  });
  return clone.innerText?.trim() || clone.textContent?.trim() || "";
}

function hasCode(el) {
  return !!el?.querySelector("pre, code");
}
