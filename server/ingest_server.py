"""
Local ingest server — receives Q&A chunks from the browser extension,
stores them in MongoDB, and triggers Qdrant embedding for new chunks.

Run: python server/ingest_server.py
Port: 8765
"""

import sys
import threading
import importlib
from pathlib import Path
from datetime import datetime

sys.path.append(str(Path(__file__).parent.parent))

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn

from store.mongo_store import get_chunk, upsert_chunks, _get_col
from server.embedder import embed_chunk

app = FastAPI(title="Personal RAG Ingest Server")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8765", "chrome-extension://*"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


# ── Config metadata — description + type for each key ─────────
CONFIG_META = {
    "OLLAMA_SUMMARIZE_MODEL":   {"desc": "Ollama model used to summarize retrieved chunks. Smaller = faster.", "type": "str"},
    "OLLAMA_QUERY_EXPAND_MODEL":{"desc": "Ollama model used to expand your search query into variants.", "type": "str"},
    "OLLAMA_HOST":              {"desc": "URL of your local Ollama server.", "type": "str"},
    "OLLAMA_EMBED_MODEL":       {"desc": "Embedding model used to convert text to vectors (stored in Qdrant).", "type": "str"},
    "RERANK_MODEL":             {"desc": "Cross-encoder model for reranking retrieved chunks by relevance.", "type": "str"},
    "QDRANT_HOST":              {"desc": "Hostname of the Qdrant vector database.", "type": "str"},
    "QDRANT_PORT":              {"desc": "Port of the Qdrant vector database.", "type": "int"},
    "COLLECTION_NAME":          {"desc": "Qdrant collection name where embeddings are stored.", "type": "str"},
    "VECTOR_SIZE":              {"desc": "Embedding vector dimension — must match your embed model output.", "type": "int"},
    "BATCH_SIZE":               {"desc": "Number of chunks processed per ingestion batch.", "type": "int"},
    "SENT_WINDOW":              {"desc": "Number of sentences per embedding segment.", "type": "int"},
    "SENT_OVERLAP":             {"desc": "Sentence overlap between consecutive segments.", "type": "int"},
    "MONGO_URI":                {"desc": "MongoDB connection URI.", "type": "str"},
    "MONGO_DB":                 {"desc": "MongoDB database name.", "type": "str"},
    "MONGO_COLLECTION":         {"desc": "MongoDB collection name where full chunks are stored.", "type": "str"},
    "TOP_K_RETRIEVE":           {"desc": "Number of candidate chunks fetched from Qdrant per query variant.", "type": "int"},
    "TOP_K_RERANK":             {"desc": "Number of final chunks kept after cross-encoder reranking.", "type": "int"},
    "NUM_QUERY_VARIANTS":       {"desc": "How many query variants the expander generates.", "type": "int"},
    "TOTAL_CONTEXT_BUDGET":     {"desc": "Total character budget across all chunks fed into the summarizer.", "type": "int"},
    "SUMMARIZER_NUM_PREDICT":   {"desc": "Max tokens the generator can produce per response.", "type": "int"},
    "GROQ_MODEL":               {"desc": "Groq model for generation. Used when GROQ_API_KEY is set. Recommended: llama-3.3-70b-versatile, llama-3.1-8b-instant, llama3-8b-8192.", "type": "str"},
    # API keys
    "GROQ_API_KEY":             {"desc": "Groq API key — enables fast cloud generation instead of local Ollama. Get one free at console.groq.com.", "type": "secret"},
    "OPENAI_API_KEY":           {"desc": "OpenAI API key (optional — reserved for future use).", "type": "secret"},
    "ANTHROPIC_API_KEY":        {"desc": "Anthropic API key (optional — reserved for future use).", "type": "secret"},
    "GEMINI_API_KEY":           {"desc": "Google Gemini API key (optional — reserved for future use).", "type": "secret"},
}

# API key storage file (separate from config.py, never committed)
_API_KEYS_FILE = Path(__file__).parent.parent / ".api_keys"


def _load_api_keys() -> dict:
    if not _API_KEYS_FILE.exists():
        return {}
    keys = {}
    for line in _API_KEYS_FILE.read_text().splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            keys[k.strip()] = v.strip()
    return keys


def _save_api_keys(keys: dict):
    lines = [f"{k}={v}" for k, v in keys.items()]
    _API_KEYS_FILE.write_text("\n".join(lines))


def _read_config() -> dict:
    import config as cfg
    importlib.reload(cfg)
    api_keys = _load_api_keys()
    result = {}
    for key, meta in CONFIG_META.items():
        if meta["type"] == "secret":
            result[key] = {"value": api_keys.get(key, ""), **meta}
        else:
            result[key] = {"value": getattr(cfg, key, ""), **meta}
    return result


def _write_config(updates: dict):
    import config as cfg
    importlib.reload(cfg)

    config_path = Path(__file__).parent.parent / "config.py"
    text = config_path.read_text()

    api_keys = _load_api_keys()
    api_key_names = {k for k, m in CONFIG_META.items() if m["type"] == "secret"}

    for key, value in updates.items():
        if key not in CONFIG_META:
            continue
        if key in api_key_names:
            api_keys[key] = value
            continue
        meta = CONFIG_META[key]
        if meta["type"] == "int":
            new_val = str(int(value))
        else:
            new_val = f"'{value}'"

        import re
        pattern = rf"^({re.escape(key)}\s*=\s*).*$"
        text = re.sub(pattern, rf"\g<1>{new_val}", text, flags=re.MULTILINE)

    config_path.write_text(text)
    _save_api_keys(api_keys)


def _read_prompts() -> dict:
    import prompts as p
    importlib.reload(p)
    return {
        "QUERY_EXPANDER_PROMPT": getattr(p, "QUERY_EXPANDER_PROMPT", ""),
        "SUMMARIZE_PROMPT":      getattr(p, "SUMMARIZE_PROMPT", ""),
    }


def _write_prompts(updates: dict):
    prompts_path = Path(__file__).parent.parent / "prompts.py"
    text = prompts_path.read_text()
    import re
    for key, value in updates.items():
        escaped = value.replace('\\', '\\\\').replace('"""', '\\"\\"\\"')
        pattern = rf'{re.escape(key)}\s*=\s*""".*?"""'
        replacement = f'{key} = """{escaped}"""'
        text = re.sub(pattern, replacement, text, flags=re.DOTALL)
    prompts_path.write_text(text)


# ── Models ─────────────────────────────────────────────────────

class ChunkPayload(BaseModel):
    chunk_hash:     str
    source:         str
    url:            str
    title:          str
    exported_at:    str
    pair_index:     int
    total_pairs:    int
    user_text:      str
    assistant_text: str
    has_code:       bool = False
    code_blocks:    list = []
    images:         list = []


class SearchPayload(BaseModel):
    query: str


class ConfigUpdate(BaseModel):
    updates: dict


class PromptsUpdate(BaseModel):
    updates: dict


# ── Existing endpoints ──────────────────────────────────────────

@app.get("/health")
def health():
    count = _get_col().count_documents({})
    return {"status": "ok", "chunks_stored": count}


@app.get("/exists/{chunk_hash}")
def exists(chunk_hash: str):
    doc = get_chunk(chunk_hash)
    return {"exists": doc is not None}


@app.post("/ingest")
def ingest(payload: ChunkPayload):
    chunk = payload.model_dump()

    if get_chunk(chunk["chunk_hash"]):
        return {"status": "already_exists"}

    upsert_chunks([chunk])
    print(f"[server] Stored chunk {chunk['chunk_hash'][:12]} | {chunk['source']} | pair {chunk['pair_index']}")

    threading.Thread(target=_embed_background, args=(chunk,), daemon=True).start()
    return {"status": "stored", "chunk_hash": chunk["chunk_hash"]}


def _embed_background(chunk: dict):
    try:
        embed_chunk(chunk)
        print(f"[server] Embedded {chunk['chunk_hash'][:12]}")
    except Exception as e:
        print(f"[server] Embedding failed for {chunk['chunk_hash'][:12]}: {e}")


# ── New endpoints ───────────────────────────────────────────────

@app.post("/search")
async def search_endpoint(payload: SearchPayload):
    import json
    from fastapi.responses import StreamingResponse

    async def event_stream():
        try:
            from retrieval.query_expander import generate_queries
            from retrieval.retriever      import retrieve_chunk_pool
            from retrieval.reranker       import rerank
            from retrieval.postprocessor  import postprocess
            from retrieval.summarizer     import summarize_async

            def send(data: dict) -> str:
                return f"data: {json.dumps(data)}\n\n"

            # Step 1 — expand query
            yield send({"step": "expanding", "msg": "Expanding query…"})
            queries = await generate_queries(payload.query)
            yield send({"step": "expanded", "queries": queries})

            # Step 2 — retrieve
            yield send({"step": "retrieving", "msg": f"Searching {len(queries)} query variants…"})
            pool = await retrieve_chunk_pool(queries)
            yield send({"step": "retrieved", "count": len(pool)})

            # Step 3 — rerank
            yield send({"step": "reranking", "msg": f"Reranking {len(pool)} candidates…"})
            ranked  = rerank(payload.query, pool)
            results = postprocess(ranked)
            yield send({"step": "reranked", "count": len(results)})

            # Step 4 — generate
            yield send({"step": "generating", "msg": "Generating answer…"})
            summary = await summarize_async(payload.query, results)

            # Final result
            chunks = []
            for i, c in enumerate(results, 1):
                chunks.append({
                    "index":          i,
                    "score":          round(c["score"], 3),
                    "title":          c.get("title", ""),
                    "url":            c.get("url", ""),
                    "pair_index":     c.get("pair_index"),
                    "user_text":      c.get("user_text", "")[:300],
                    "assistant_text": c.get("assistant_text", "")[:300],
                })
            yield send({"step": "done", "summary": summary, "chunks": chunks})

        except Exception as e:
            yield f"data: {json.dumps({'step': 'error', 'msg': str(e)})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.get("/config")
def get_config():
    return _read_config()


@app.post("/config")
def post_config(payload: ConfigUpdate):
    try:
        _write_config(payload.updates)
        return {"status": "ok"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/prompts")
def get_prompts():
    return _read_prompts()


@app.post("/prompts")
def post_prompts(payload: PromptsUpdate):
    try:
        _write_prompts(payload.updates)
        return {"status": "ok"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/services")
def get_services():
    import subprocess
    results = {}

    # Qdrant
    try:
        import httpx
        r = httpx.get("http://localhost:6333/healthz", timeout=2)
        results["qdrant"] = {"ok": "passed" in r.text, "label": "Qdrant", "port": 6333}
    except:
        results["qdrant"] = {"ok": False, "label": "Qdrant", "port": 6333}

    # MongoDB
    try:
        from pymongo import MongoClient
        MongoClient("mongodb://localhost:27017", serverSelectionTimeoutMS=2000).admin.command("ping")
        results["mongodb"] = {"ok": True, "label": "MongoDB", "port": 27017}
    except:
        results["mongodb"] = {"ok": False, "label": "MongoDB", "port": 27017}

    # Ollama
    try:
        import httpx
        r = httpx.get("http://localhost:11434", timeout=2)
        results["ollama"] = {"ok": r.status_code < 400, "label": "Ollama", "port": 11434}
    except:
        results["ollama"] = {"ok": False, "label": "Ollama", "port": 11434}

    # FastAPI (self)
    results["fastapi"] = {"ok": True, "label": "FastAPI", "port": 8765}

    return results


@app.post("/restart/{service}")
def restart_service(service: str):
    import subprocess, shutil
    try:
        if service == "qdrant":
            if not shutil.which("qdrant"):
                raise Exception("qdrant binary not found")
            subprocess.Popen(["qdrant"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif service == "mongodb":
            subprocess.Popen(
                ["mongod", "--fork", "--logpath", "/tmp/mongod.log", "--dbpath",
                 str(Path.home() / "data/db")],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        elif service == "ollama":
            subprocess.Popen(["ollama", "serve"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif service == "fastapi":
            script = str(Path(__file__).resolve())
            subprocess.Popen(
                [sys.executable, script],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        else:
            raise HTTPException(status_code=400, detail=f"Unknown service: {service}")
        return {"status": "started", "service": service}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/history")
def get_history(limit: int = 20):
    col  = _get_col()
    docs = list(col.find({}, {
        "_id": 1, "title": 1, "url": 1, "source": 1,
        "pair_index": 1, "total_pairs": 1, "exported_at": 1,
    }).sort("exported_at", -1).limit(limit))
    for d in docs:
        d["chunk_hash"] = d.pop("_id")
    return {"history": docs}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")
