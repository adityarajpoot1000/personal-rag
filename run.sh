#!/bin/bash
# run.sh — start MongoDB + Qdrant + Ollama + FastAPI for personal-rag

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "========================================="
echo "  Personal RAG — Service Startup"
echo "========================================="

# ── 1. MongoDB ────────────────────────────────────────────────
echo ""
echo "[1/4] MongoDB..."

if mongosh --eval "db.runCommand({ping:1})" --quiet >/dev/null 2>&1; then
    echo "  ✅ MongoDB already running."
else
    if ! command -v mongod >/dev/null 2>&1; then
        echo "  ❌ mongod not found. Install: brew install mongodb-community"
        exit 1
    fi

    echo "  Starting MongoDB..."
    mkdir -p "$HOME/data/db"
    mongod --fork --logpath /tmp/mongod.log --dbpath "$HOME/data/db"

    for i in {1..15}; do
        mongosh --eval "db.runCommand({ping:1})" --quiet >/dev/null 2>&1 && break
        sleep 1
    done
    echo "  ✅ MongoDB started."
fi

# ── 2. Qdrant (native binary) ─────────────────────────────────
echo ""
echo "[2/4] Qdrant..."

if curl -s http://localhost:6333/healthz 2>/dev/null | grep -q "passed"; then
    echo "  ✅ Qdrant already running."
else
    if ! command -v qdrant >/dev/null 2>&1; then
        echo "  ❌ qdrant binary not found. Install it:"
        echo "     curl -L https://github.com/qdrant/qdrant/releases/download/v1.13.6/qdrant-aarch64-apple-darwin.tar.gz | tar xz -C /opt/homebrew/bin"
        exit 1
    fi

    echo "  Starting Qdrant..."
    qdrant --config-path "$HOME/.config/qdrant/config.yaml" \
        > /tmp/qdrant.log 2>&1 &
    echo "  PID=$! (logs: /tmp/qdrant.log)"

    for i in {1..15}; do
        if curl -s http://localhost:6333/healthz 2>/dev/null | grep -q "passed"; then
            break
        fi
        sleep 1
    done
    echo "  ✅ Qdrant started."
fi

# ── 3. Ollama ─────────────────────────────────────────────────
echo ""
echo "[3/4] Ollama..."

if curl -s http://localhost:11434 >/dev/null 2>&1; then
    echo "  ✅ Ollama already running."
else
    if ! command -v ollama >/dev/null 2>&1; then
        echo "  ❌ ollama not found. Install: brew install ollama"
        exit 1
    fi

    echo "  Starting Ollama..."
    ollama serve > /tmp/ollama-rag.log 2>&1 &
    echo "  PID=$! (logs: /tmp/ollama-rag.log)"

    for i in {1..15}; do
        curl -s http://localhost:11434 >/dev/null 2>&1 && break
        sleep 1
    done
    echo "  ✅ Ollama started."
fi

# ── 4. FastAPI ────────────────────────────────────────────────
echo ""
echo "[4/4] FastAPI server (port 8765)..."

if curl -s http://localhost:8765/health >/dev/null 2>&1; then
    echo "  ✅ FastAPI already running."
else
    echo "  Starting FastAPI server..."
    source "$SCRIPT_DIR/rag_env/bin/activate"
    PYTHONPATH="$SCRIPT_DIR" python "$SCRIPT_DIR/server/ingest_server.py" \
        > /tmp/fastapi-rag.log 2>&1 &
    echo "  PID=$! (logs: /tmp/fastapi-rag.log)"

    for i in {1..20}; do
        curl -s http://localhost:8765/health >/dev/null 2>&1 && break
        sleep 1
    done
    echo "  ✅ FastAPI started."
fi

# ── Health Check ───────────────────────────────────────────────
echo ""
echo "========================================="
echo "  Health Checks"
echo "========================================="

ALL_OK=1

if mongosh --eval "db.runCommand({ping:1})" --quiet >/dev/null 2>&1; then
    echo "  ✅ MongoDB        localhost:27017"
else
    echo "  ❌ MongoDB        not responding — check: cat /tmp/mongod.log"
    ALL_OK=0
fi

if curl -s http://localhost:6333/healthz 2>/dev/null | grep -q "passed"; then
    echo "  ✅ Qdrant         http://localhost:6333"
else
    echo "  ❌ Qdrant         not responding — check: cat /tmp/qdrant.log"
    ALL_OK=0
fi

if curl -s http://localhost:11434 >/dev/null 2>&1; then
    echo "  ✅ Ollama         http://localhost:11434"
else
    echo "  ❌ Ollama         not responding — check: cat /tmp/ollama-rag.log"
    ALL_OK=0
fi

if curl -s http://localhost:8765/health >/dev/null 2>&1; then
    CHUNKS=$(curl -s http://localhost:8765/health | python3 -c "import sys,json; print(json.load(sys.stdin)['chunks_stored'])")
    echo "  ✅ FastAPI        http://localhost:8765  ($CHUNKS chunks stored)"
else
    echo "  ❌ FastAPI        not responding — check: cat /tmp/fastapi-rag.log"
    ALL_OK=0
fi

echo ""
if [ "$ALL_OK" = "1" ]; then
    echo "  All services up."
    echo "  Browser extension ingests automatically while you browse claude.ai / perplexity.ai"
else
    echo "  Some services failed — check errors above."
    exit 1
fi
echo "========================================="
