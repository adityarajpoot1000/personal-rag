# ── Models ─────────────────────────────────────────────────────
OLLAMA_SUMMARIZE_MODEL     = 'gemma4'
OLLAMA_QUERY_EXPAND_MODEL  = 'gemma3:1b'
OLLAMA_HOST                = 'http://localhost:11434'
OLLAMA_EMBED_MODEL         = 'bge-m3'
RERANK_MODEL               = 'cross-encoder/ms-marco-MiniLM-L-6-v2'

# ── Qdrant ─────────────────────────────────────────────────────
QDRANT_HOST       = 'localhost'
QDRANT_PORT       = 6333
COLLECTION_NAME   = 'Conversations'
VECTOR_SIZE       = 1024

# ── Ingestion ──────────────────────────────────────────────────
BATCH_SIZE        = 10
JSONL_PATH        = "data/chunks/conversations.jsonl"
SENT_WINDOW       = 5
SENT_OVERLAP      = 1

# ── MongoDB ────────────────────────────────────────────────────
MONGO_URI         = 'mongodb://localhost:27017'
MONGO_DB          = 'personal_rag'
MONGO_COLLECTION  = 'chunks'

# ── Retrieval ──────────────────────────────────────────────────
TOP_K_RETRIEVE    = 20
TOP_K_RERANK      = 10
NUM_QUERY_VARIANTS = 5
TOTAL_CONTEXT_BUDGET = 12000

# ── Groq (optional — overrides Ollama for generation if key is set) ──
GROQ_MODEL = 'llama-3.3-70b-versatile'

# ── Generation ─────────────────────────────────────────────────
SUMMARIZER_NUM_PREDICT = 2048

# ── Prompts ────────────────────────────────────────────────────
# All prompts are in prompts.py — import from there