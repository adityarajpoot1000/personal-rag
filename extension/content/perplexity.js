// Content script for perplexity.ai

const SOURCE = "perplexity";

function getConversationTitle() {
  return document.title?.replace(" | Perplexity", "").replace(" - Perplexity", "").trim() || "untitled";
}

function getConversationUrl() {
  return window.location.href;
}

// Each turn has a [class*="group/query"] element (h1 for first, div for follow-ups)
// and a corresponding #markdown-content-{n} answer block.
// A pair is complete when #markdown-content-{n} exists in the DOM.
function getCompletedPairs() {
  const pairs = [];
  const queryEls = Array.from(document.querySelectorAll('[class*="group/query"]'));

  for (let i = 0; i < queryEls.length; i++) {
    const answerEl = document.getElementById(`markdown-content-${i}`);
    if (!answerEl) continue; // answer not rendered yet

    // Sanity: answer must have some text
    const answerText = answerEl.innerText?.trim() || answerEl.textContent?.trim() || "";
    if (!answerText) continue;

    pairs.push({ queryEl: queryEls[i], answerEl, index: i });
  }

  return pairs;
}

async function processPairs() {
  const pairs = getCompletedPairs();
  const title = getConversationTitle();
  const url = getConversationUrl();
  const totalPairs = pairs.length;

  await Promise.all(pairs.map(async ({ queryEl, answerEl, index }) => {
    const userText = extractText(queryEl);
    const assistantText = extractText(answerEl);

    if (!userText || !assistantText) return;

    const hash = await makeHash(SOURCE, title, index, userText, assistantText);
    if (await chunkExists(hash)) return;

    const chunk = {
      chunk_hash:     hash,
      source:         SOURCE,
      url:            url,
      title:          title,
      exported_at:    new Date().toISOString(),
      pair_index:     index,
      total_pairs:    totalPairs,
      user_text:      userText,
      assistant_text: assistantText,
      has_code:       hasCode(answerEl) || hasCode(queryEl),
      code_blocks:    [],
      images:         [],
    };

    const ok = await sendChunk(chunk);
    if (ok) {
      console.log(`[RAG] Stored perplexity pair ${index}: ${userText.slice(0, 60)}…`);
    }
  }));
}

function startObserver() {
  let debounce = null;

  const observer = new MutationObserver(() => {
    clearTimeout(debounce);
    debounce = setTimeout(processPairs, 1500);
  });

  const target = document.querySelector('main') || document.body;
  observer.observe(target, { childList: true, subtree: true });

  processPairs();
}

function waitForChat() {
  const check = setInterval(() => {
    if (document.querySelector('[class*="group/query"]') || document.getElementById('markdown-content-0')) {
      clearInterval(check);
      startObserver();
    }
  }, 500);
}

waitForChat();
