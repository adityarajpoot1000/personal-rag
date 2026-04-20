import asyncio
import re
import sys
from collections import Counter
from pathlib import Path

import ollama
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import SparseVector

sys.path.append(str(Path(__file__).parent.parent))
from config import (
    QDRANT_HOST, QDRANT_PORT, COLLECTION_NAME,
    OLLAMA_EMBED_MODEL, TOP_K_RETRIEVE,
)

_qdrant = AsyncQdrantClient(host=QDRANT_HOST, port=QDRANT_PORT, check_compatibility=False)
_ollama = ollama.AsyncClient()


async def _embed(text: str) -> list[float]:
    r = await _ollama.embeddings(model=OLLAMA_EMBED_MODEL, prompt=text)
    return r["embedding"]


def _build_sparse(text: str) -> SparseVector:
    tokens = re.findall(r'\b\w+\b', text.lower())
    tf     = Counter(tokens)
    return SparseVector(
        indices=[abs(hash(t)) % 2**24 for t in tf],
        values=[float(c) for c in tf.values()],
    )


def _rrf(ranked_lists: list[list[str]], k: int = 60) -> list[str]:
    scores = {}
    for ranked in ranked_lists:
        for rank, uid in enumerate(ranked):
            scores[uid] = scores.get(uid, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores, key=lambda x: scores[x], reverse=True)


async def _search_one(query: str, limit: int) -> tuple[list[str], list[str], dict]:
    vec    = await _embed(query)
    sparse = _build_sparse(query)

    dense_task = _qdrant.query_points(
        collection_name=COLLECTION_NAME,
        query=vec,
        using="dense",
        limit=limit,
        with_payload=True,
    )
    bm25_task = _qdrant.query_points(
        collection_name=COLLECTION_NAME,
        query=sparse,
        using="bm25",
        limit=limit,
        with_payload=True,
    )

    dense_hits, bm25_hits = await asyncio.gather(dense_task, bm25_task)

    payload_map = {}
    for h in dense_hits.points + bm25_hits.points:
        uid = str(h.id)
        if uid not in payload_map:
            payload_map[uid] = h.payload

    return (
        [str(h.id) for h in dense_hits.points],
        [str(h.id) for h in bm25_hits.points],
        payload_map,
    )


async def retrieve_chunk_pool(
    queries: list[str],
    limit: int = TOP_K_RETRIEVE,
) -> dict[str, dict]:
    """
    Embed all queries and run dense + BM25 searches in parallel.
    Fuse with RRF. Returns {point_id: payload} best-first.
    """
    results = await asyncio.gather(*[_search_one(q, limit) for q in queries])

    all_ranked_lists   = []
    master_payload_map = {}
    for dense_ids, bm25_ids, payload_map in results:
        all_ranked_lists.extend([dense_ids, bm25_ids])
        master_payload_map.update(payload_map)

    fused_ids = _rrf(all_ranked_lists)
    pool = {
        uid: master_payload_map[uid]
        for uid in fused_ids
        if uid in master_payload_map
    }

    print(f"[retriever] {len(queries)} queries × 2 searches → {len(pool)} unique segments in pool")
    return pool


if __name__ == "__main__":
    from retrieval.query_expander import generate_queries

    async def _main():
        q    = "how does chunking work"
        pool = await retrieve_chunk_pool(await generate_queries(q))
        for i, (uid, p) in enumerate(list(pool.items())[:3], 1):
            print(f"\n[{i}] {p.get('title','')} | {p.get('segment_role')} seg {p.get('segment_index')}")

    asyncio.run(_main())
