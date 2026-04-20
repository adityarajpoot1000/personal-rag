// Content script for claude.ai
// Selectors based on claude.ai DOM structure (verified against saved HTML)

const SOURCE = "claude";

function getConversationTitle() {
  return document.title?.replace(" - Claude", "").trim() || "untitled";
}

function getConversationUrl() {
  return window.location.href;
}

// Returns [{userEl, assistantEl}, ...] for all complete Q&A pairs on the page.
// A pair is "complete" when the assistant block has data-is-streaming="false".
function getCompletedPairs() {
  const pairs = [];

  // Each turn group contains one user message and one assistant response
  // User: [data-testid="user-message"]
  // Assistant: [data-is-streaming="false"]
  const userMsgs = Array.from(document.querySelectorAll('[data-testid="user-message"]'));

  for (const userEl of userMsgs) {
    // Walk up to the turn container, then find the next sibling assistant block
    // Claude wraps each turn in a group div; the assistant block follows immediately
    let container = userEl;
    while (container && !container.dataset?.testRenderCount && container !== document.body) {
      container = container.parentElement;
    }
    if (!container || container === document.body) continue;

    // The assistant response is in the next sibling group
    const nextGroup = container.nextElementSibling;
    if (!nextGroup) continue;

    const streamingEl = nextGroup.querySelector('[data-is-streaming]');
    if (!streamingEl || streamingEl.dataset.isStreaming !== "false") continue;

    // Get the response text container — prefer .standard-markdown (stable content div),
    // fall back to the streaming element's direct content child
    const responseEl = nextGroup.querySelector('.standard-markdown')
                    || streamingEl.querySelector('div > div')
                    || streamingEl;
    if (!responseEl) continue;

    pairs.push({ userEl, responseEl, container });
  }

  return pairs;
}

async function processPairs() {
  const pairs = getCompletedPairs();
  const title = getConversationTitle();
  const url = getConversationUrl();
  const totalPairs = pairs.length;

  await Promise.all(pairs.map(async ({ userEl, responseEl }, i) => {
    const userText = extractText(userEl);
    const assistantText = extractText(responseEl);

    if (!userText || !assistantText) return;

    const hash = await makeHash(SOURCE, title, i, userText, assistantText);
    if (await chunkExists(hash)) return;

    const chunk = {
      chunk_hash:     hash,
      source:         SOURCE,
      url:            url,
      title:          title,
      exported_at:    new Date().toISOString(),
      pair_index:     i,
      total_pairs:    totalPairs,
      user_text:      userText,
      assistant_text: assistantText,
      has_code:       hasCode(responseEl) || hasCode(userEl),
      code_blocks:    [],
      images:         [],
    };

    const ok = await sendChunk(chunk);
    if (ok) {
      console.log(`[RAG] Stored claude pair ${i}: ${userText.slice(0, 60)}…`);
    }
  }));
}

// Watch for new assistant responses completing (streaming → done)
function startObserver() {
  let debounce = null;

  const observer = new MutationObserver(() => {
    clearTimeout(debounce);
    debounce = setTimeout(processPairs, 1500);
  });

  // Observe the main chat container
  const target = document.querySelector('main') || document.body;
  observer.observe(target, { childList: true, subtree: true, attributes: true, attributeFilter: ["data-is-streaming"] });

  // Also run once on page load for already-complete conversations
  processPairs();
}

// Claude.ai is an SPA — wait for the chat to mount before observing
function waitForChat() {
  const check = setInterval(() => {
    if (document.querySelector('[data-testid="user-message"]')) {
      clearInterval(check);
      startObserver();
    }
  }, 500);
}

waitForChat();
