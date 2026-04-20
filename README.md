# Personal RAG

> Your conversations with AI are full of knowledge you've already figured out. Personal RAG lets you search all of it — instantly.

![Personal RAG sidebar showing a search result](image.png)

Browse Claude or Perplexity. Every Q&A pair gets captured, embedded, and stored locally. Later, ask anything — the sidebar finds the answer from your own past conversations, summarises it, and shows you exactly where it came from.

**Everything runs on your machine. Nothing leaves it (unless you opt in to Groq).**

---

## What it does

- **Auto-captures** Q&A pairs as you browse Claude.ai and Perplexity.ai
- **Hybrid semantic search** — dense vectors + BM25 fused with Reciprocal Rank Fusion
- **Cross-encoder reranking** — results re-scored for precision before generation
- **Query expansion** — your search becomes 5 variants so nothing relevant is missed
- **Conversational answers** — not bullet lists, not raw chunks: a natural answer synthesised from your own history
- **Fast** — Groq cloud generation (~1s) with automatic Ollama fallback if no key
- **Full sidebar UI** — search, config, prompt editing, ingestion history, service health — all in one panel

---

## Requirements

| Dependency | Purpose | Install |
|---|---|---|
| Python 3.10+ | Runtime | [python.org](https://python.org) |
| MongoDB | Full-text chunk storage | `brew install mongodb-community` |
| Qdrant | Vector database | `brew install qdrant` |
| Ollama | Local embeddings + fallback LLM | `brew install ollama` |
| Chrome / Chromium | Extension host | — |

> **Linux/Windows:** see [MongoDB](https://www.mongodb.com/docs/manual/installation/), [Qdrant](https://qdrant.tech/documentation/quick-start/), and [Ollama](https://ollama.com/download) install pages.

---

## Setup

```bash
git clone https://github.com/adityarajpoot1000/personal-rag.git
cd personal-rag
python setup.py
```

That's it. The setup script will:
- Create a virtual environment (`rag_env/`)
- Install all Python dependencies
- Check for MongoDB, Qdrant, and Ollama
- Pull the required Ollama models (`bge-m3`, `gemma3:1b`)
- Create your `.api_keys` file

---

## Quick start

**1. Start all services**

```bash
bash run.sh
```

This starts MongoDB, Qdrant, Ollama, and the FastAPI server (port 8765) — skipping anything already running.

**2. Load the Chrome extension**

1. Open `chrome://extensions`
2. Enable **Developer mode** (top right)
3. Click **Load unpacked**
4. Select the `extension/` folder from this repo

**3. Browse and capture**

Visit [claude.ai](https://claude.ai) or [perplexity.ai](https://perplexity.ai) and have conversations. The extension captures each Q&A pair silently in the background.

**4. Search your history**

Click the **Personal RAG** icon in the Chrome toolbar to open the sidebar. Type any question and hit Go.

---

## Optional: Groq API (strongly recommended)

Without Groq, answers are generated locally by Ollama (slower, needs a capable GPU or patience). With a free Groq key, generation drops to ~1 second using `llama-3.3-70b-versatile`.

1. Get a free key at [console.groq.com](https://console.groq.com)
2. Open the sidebar → **Config** tab → paste your key into `GROQ_API_KEY`
3. Click **Save Changes**

Query expansion also uses Groq automatically (`llama-3.1-8b-instant`) — making the whole pipeline significantly faster.

---

## How it works

```
You browse Claude / Perplexity
        │
        ▼
 Chrome extension captures Q&A pairs
        │
        ▼
 FastAPI server (localhost:8765)
   ├── Stores full text in MongoDB
   └── Embeds with bge-m3 → Qdrant (dense + BM25 sparse)
        │
You search from the sidebar
        │
        ▼
 Query expansion (5 variants via Groq / Ollama)
        │
        ▼
 Hybrid retrieval: dense + BM25 per variant, fused with RRF
        │
        ▼
 Cross-encoder reranking (ms-marco MiniLM)
        │
        ▼
 Context budget trimming → LLM generation (Groq → Ollama fallback)
        │
        ▼
 Conversational answer + citations shown in sidebar
```

---

## Sidebar tabs

| Tab | What it does |
|---|---|
| **Search** | Ask anything. Shows live progress steps, then your answer + citations. Recent searches saved locally. |
| **Config** | Edit every config value (models, DB settings, context budget) without touching any file. |
| **Prompts** | Edit the query expansion and summarisation prompts live. |
| **History** | Last 30 ingested conversations with source badges and links. |

The status bar at the bottom shows server health and chunk count. Click it to check Qdrant, MongoDB, Ollama, and FastAPI — with one-click restart for each.

---

## Configuration

All settings live in `config.py` and are editable from the sidebar Config tab without restarting anything.

| Key | Default | What it does |
|---|---|---|
| `GROQ_MODEL` | `llama-3.3-70b-versatile` | Generation model (when Groq key is set) |
| `OLLAMA_SUMMARIZE_MODEL` | `gemma4` | Local fallback generation model |
| `OLLAMA_EMBED_MODEL` | `bge-m3` | Embedding model (1024-dim) |
| `NUM_QUERY_VARIANTS` | `5` | How many query variants to generate |
| `TOP_K_RETRIEVE` | `20` | Candidates fetched from Qdrant per variant |
| `TOP_K_RERANK` | `10` | Results kept after cross-encoder reranking |
| `TOTAL_CONTEXT_BUDGET` | `12000` | Max characters fed to the LLM |
| `SUMMARIZER_NUM_PREDICT` | `2048` | Max tokens in the generated answer |

---

## File structure

```
personal-rag/
├── extension/          # Chrome extension (Manifest V3)
│   ├── content/        # Content scripts for Claude + Perplexity
│   ├── sidebar/        # Full sidebar UI (search, config, prompts, history)
│   └── icons/          # Extension icons
├── retrieval/          # RAG pipeline
│   ├── query_expander.py
│   ├── retriever.py    # Hybrid dense + BM25 search
│   ├── reranker.py     # Cross-encoder reranking
│   ├── postprocessor.py
│   └── summarizer.py   # Groq / Ollama generation
├── server/
│   └── ingest_server.py  # FastAPI server (all endpoints)
├── store/
│   └── mongo_store.py
├── config.py           # All tuneable parameters
├── prompts.py          # Query expansion + summarisation prompts
├── setup.py            # One-command installer
└── run.sh              # Start all services
```

---

## Nuances worth knowing

**Deduplication** — each Q&A pair gets a SHA-256 hash. Re-visiting the same conversation never creates duplicate chunks.

**Sentence-window segmentation** — each chunk is split into overlapping sentence windows (5 sentences, 1 overlap) and embedded separately. This gives much better retrieval precision than embedding full conversations.

**The stop button** — if a search is taking too long, hit Stop. The HTTP connection closes and the server-side work stops naturally.

**Config changes take effect immediately** — no server restart needed. The server reloads config on every request via `importlib.reload`.

**Groq query expansion is model-agnostic** — `llama-3.1-8b-instant` is hardcoded for expansion (cheap, fast, JSON-reliable). Your `GROQ_MODEL` setting only controls the final answer generation.

**Services panel** — click the status bar at the bottom of the sidebar to see real-time health of all four services and restart any of them with one click.

---

## Privacy

- All conversation data is stored in **your local MongoDB and Qdrant** — nothing is sent anywhere
- The Groq API key is stored in `.api_keys` (gitignored) — never in `config.py`
- If you use Groq, your query and retrieved chunks are sent to Groq's API for generation
- If you use Ollama only, the entire pipeline is 100% local and offline

---

## Troubleshooting

**Server offline in sidebar** — run `bash run.sh` and check the output for errors.

**Search returns nothing** — you need to have browsed Claude or Perplexity with the extension loaded first. Check the History tab to confirm chunks were ingested.

**Groq not working** — open the Config tab and verify `GROQ_API_KEY` is set. The server falls back to Ollama silently on any Groq error.

**Ollama model missing** — run `ollama pull bge-m3` and `ollama pull gemma4` (or whatever model you've configured).

**Port 8765 already in use** — another instance is running. Use the services panel to restart FastAPI, or `pkill -f ingest_server.py`.

---

## License

MIT
