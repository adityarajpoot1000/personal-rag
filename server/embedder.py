"""
Single-chunk embedder — mirrors embed_chunks.py but for one chunk at a time.
Called by ingest_server after a new chunk is stored in MongoDB.
"""

import sys
import uuid
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))

import ollama
from qdrant_client import QdrantClient
from qdrant_client.models import PointStruct, SparseVector

from config import (
    QDRANT_HOST, QDRANT_PORT, COLLECTION_NAME,
    OLLAMA_EMBED_MODEL, SENT_WINDOW, SENT_OVERLAP,
)
from ingest.embed_chunks import split_into_segments, build_bm25_sparse, get_embedding


_client = None

def _qdrant():
    global _client
    if _client is None:
        _client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT, check_compatibility=False)
    return _client


def embed_chunk(chunk: dict):
    client = _qdrant()

    chunk_hash   = chunk["chunk_hash"]
    base_payload = {
        "chunk_hash":  chunk_hash,
        "source":      chunk.get("source", ""),
        "title":       chunk.get("title", ""),
        "url":         chunk.get("url", ""),
        "exported_at": chunk.get("exported_at", ""),
        "pair_index":  chunk.get("pair_index"),
        "has_code":    chunk.get("has_code", False),
    }

    points = []

    q_segs = split_into_segments(chunk.get("user_text", ""),      SENT_WINDOW, SENT_OVERLAP)
    a_segs = split_into_segments(chunk.get("assistant_text", ""), SENT_WINDOW, SENT_OVERLAP)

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

    if points:
        client.upsert(collection_name=COLLECTION_NAME, points=points)
        print(f"[embedder] {len(points)} points → Qdrant for {chunk_hash[:12]}")
