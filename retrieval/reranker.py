from sentence_transformers import CrossEncoder
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))
from config import RERANK_MODEL, TOP_K_RERANK

_reranker = CrossEncoder(RERANK_MODEL)

def rerank(original_query: str, chunk_pool: dict) -> list[tuple[float, dict]]:
    """
    Score all chunks against original query.
    Returns [(score, payload), ...] sorted best-first. No filtering, no fetching.
    """
    payloads = list(chunk_pool.values())

    if not payloads:
        print("[reranker] Empty pool")
        return []

    pairs  = [
        (original_query, p.get("segment_text", ""))
        for p in payloads
    ]
    scores = _reranker.predict(pairs)
    ranked = sorted(zip(scores, payloads), key=lambda x: x[0], reverse=True)

    print(f"[reranker] Scored {len(payloads)} chunks")
    return [(float(s), p) for s, p in ranked]