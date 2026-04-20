import json
import time
import sys
import uuid
from pathlib import Path
import re
from collections import Counter

import ollama
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance, VectorParams, SparseVectorParams, SparseIndexParams,
    PointStruct, SparseVector
)

sys.path.append(str(Path(__file__).parent.parent))
from config import (
    QDRANT_HOST, QDRANT_PORT, COLLECTION_NAME,
    OLLAMA_EMBED_MODEL, VECTOR_SIZE, BATCH_SIZE, JSONL_PATH,
    SENT_WINDOW, SENT_OVERLAP,
)
from store.mongo_store import upsert_chunks


# ── Embedding ──────────────────────────────────────────────────
def get_embedding(text: str) -> list[float]:
    return ollama.embeddings(model=OLLAMA_EMBED_MODEL, prompt=text)["embedding"]


def build_bm25_sparse(text: str) -> tuple[list[int], list[float]]:
    tokens  = re.findall(r'\b\w+\b', text.lower())
    tf      = Counter(tokens)
    indices = [abs(hash(t)) % 2**24 for t in tf]
    values  = [float(c) for c in tf.values()]
    return indices, values


# ── Sentence-window segmentation ──────────────────────────────
MAX_SEGMENT_CHARS = 4000   # hard cap per segment (~1000 tokens for bge-m3)
SENT_SPLIT_RE     = re.compile(r'(?<=[.!?])\s+')

def _split_sentences(text: str) -> list[str]:
    """Split text into individual sentences."""
    sentences = SENT_SPLIT_RE.split(text.strip())
    return [s.strip() for s in sentences if s.strip()]

def split_into_segments(text: str, window: int, overlap: int) -> list[str]:
    """
    Window over sentences (not paragraphs): each segment = `window` sentences,
    sliding by (window - overlap) sentences. Any segment that still exceeds
    MAX_SEGMENT_CHARS is hard-chopped at that boundary.
    """
    if not text.strip():
        return []

    sentences = _split_sentences(text)
    if not sentences:
        return [text[:MAX_SEGMENT_CHARS]]

    segments = []
    step = max(1, window - overlap)
    for start in range(0, len(sentences), step):
        group = ' '.join(sentences[start:start + window])
        # hard cap — chop if a window is still too long
        for i in range(0, len(group), MAX_SEGMENT_CHARS):
            segments.append(group[i:i + MAX_SEGMENT_CHARS])
        if start + window >= len(sentences):
            break

    return segments


# ── Qdrant Collection ──────────────────────────────────────────
def setup_collection(client: QdrantClient):
    existing = [c.name for c in client.get_collections().collections]
    if COLLECTION_NAME in existing:
        client.delete_collection(COLLECTION_NAME)
        print(f"[embed] Deleted old '{COLLECTION_NAME}'")

    client.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config={
            "dense": VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
        },
        sparse_vectors_config={
            "bm25": SparseVectorParams(index=SparseIndexParams(on_disk=False))
        }
    )
    print(f"[embed] Created '{COLLECTION_NAME}' (1 dense + 1 sparse, dim={VECTOR_SIZE})")


def safe_upsert(client: QdrantClient, points: list) -> tuple[int, int]:
    try:
        client.upsert(collection_name=COLLECTION_NAME, points=points)
        return len(points), 0
    except Exception:
        uploaded = failed = 0
        for p in points:
            try:
                client.upsert(collection_name=COLLECTION_NAME, points=[p])
                uploaded += 1
            except Exception as e:
                print(f"\n[embed] ❌ FAILED point {p.id}: {e}")
                failed += 1
        return uploaded, failed


# ── Main Ingestion Loop ────────────────────────────────────────
def embed_and_store(jsonl_path: str = JSONL_PATH):
    client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT, check_compatibility=False)
    setup_collection(client)

    jsonl = Path(jsonl_path)
    if not jsonl.exists():
        print(f"[embed] ❌ File not found: {jsonl_path}")
        return

    chunks = []
    with open(jsonl, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                chunks.append(json.loads(line))

    total    = len(chunks)
    uploaded = skipped = failed = 0
    total_points = 0

    print(f"[embed] {total} chunks → MongoDB + Qdrant segments")

    # ── store full chunks in MongoDB ───────────────────────────
    upsert_chunks(chunks)
    print(f"[embed] {total} chunks stored in MongoDB")

    # ── embed segments into Qdrant ─────────────────────────────
    for i in range(0, total, BATCH_SIZE):
        batch  = chunks[i:i + BATCH_SIZE]
        points = []

        for chunk in batch:
            try:
                chunk_hash = chunk["chunk_hash"]
                q_segs     = split_into_segments(chunk.get("user_text", ""),      SENT_WINDOW, SENT_OVERLAP)
                a_segs     = split_into_segments(chunk.get("assistant_text", ""), SENT_WINDOW, SENT_OVERLAP)

                base_payload = {
                    "chunk_hash":   chunk_hash,
                    "source":       chunk.get("source", ""),
                    "title":        chunk.get("title", ""),
                    "url":          chunk.get("url", ""),
                    "exported_at":  chunk.get("exported_at", ""),
                    "pair_index":   chunk.get("pair_index"),
                    "has_code":     chunk.get("has_code", False),
                }

                for seg_idx, seg_text in enumerate(q_segs):
                    sp_idx, sp_val = build_bm25_sparse(seg_text)
                    points.append(PointStruct(
                        id      = str(uuid.uuid4()),
                        vector  = {
                            "dense": get_embedding(f"Q: {seg_text}"),
                            "bm25":  SparseVector(indices=sp_idx, values=sp_val),
                        },
                        payload = {
                            **base_payload,
                            "segment_role":   "question",
                            "segment_index":  seg_idx,
                            "total_segments": len(q_segs),
                            "segment_text":   seg_text,
                        }
                    ))

                for seg_idx, seg_text in enumerate(a_segs):
                    sp_idx, sp_val = build_bm25_sparse(seg_text)
                    points.append(PointStruct(
                        id      = str(uuid.uuid4()),
                        vector  = {
                            "dense": get_embedding(f"A: {seg_text}"),
                            "bm25":  SparseVector(indices=sp_idx, values=sp_val),
                        },
                        payload = {
                            **base_payload,
                            "segment_role":   "answer",
                            "segment_index":  seg_idx,
                            "total_segments": len(a_segs),
                            "segment_text":   seg_text,
                        }
                    ))

            except Exception as e:
                print(f"\n[embed] ⚠️  Skipped {chunk.get('chunk_hash', '?')[:12]}: {e}")
                skipped += 1

        total_points += len(points)
        if points:
            u, f   = safe_upsert(client, points)
            uploaded += u
            failed   += f

        done = min(i + BATCH_SIZE, total)
        print(f"[embed] {done}/{total} chunks | points: {total_points} | uploaded: {uploaded}", end='\r')
        time.sleep(0.05)

    print(f"\n[embed] Points built : {total_points}")
    print(f"[embed] Uploaded     : {uploaded} | Failed: {failed} | Skipped: {skipped}")
    info = client.get_collection(COLLECTION_NAME)
    print(f"[embed] Qdrant total : {info.points_count}")
    print(f"[embed] ✅ Done.")


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else JSONL_PATH
    embed_and_store(path)
