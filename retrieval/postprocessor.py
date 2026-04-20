import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))
from config import TOP_K_RERANK, TOTAL_CONTEXT_BUDGET
from store.mongo_store import get_chunks


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "..."


def postprocess(
    ranked: list[tuple[float, dict]],
    top_k: int = TOP_K_RERANK,
) -> list[dict]:
    """
    1. Keep only positive cross-encoder scores, top_k
    2. Deduplicate by chunk_hash (keep highest score per chunk)
    3. Fetch full text from MongoDB
    4. Apply context budget truncation
    """
    if not ranked:
        return []

    # positive only, deduplicate by chunk_hash then by (url, pair_index)
    seen    = {}
    for score, payload in ranked:
        if score <= 0:
            continue
        h = payload.get("chunk_hash")
        if h not in seen or score > seen[h][0]:
            seen[h] = (score, payload)

    # secondary dedup: same conversation pair may have multiple chunk_hashes
    content_seen = {}
    deduped = {}
    for h, (score, payload) in seen.items():
        key = (payload.get("url", ""), payload.get("pair_index"))
        if key not in content_seen or score > content_seen[key][0]:
            content_seen[key] = (score, h)
    deduped = {h: seen[h] for _, h in content_seen.values()}
    seen = deduped

    top = sorted(seen.values(), key=lambda x: x[0], reverse=True)[:top_k]

    if not top:
        print("[postprocessor] no positive-scoring segments")
        return []

    # batch fetch from MongoDB
    hashes   = [payload.get("chunk_hash") for _, payload in top]
    mongo_docs = get_chunks(hashes)

    per_hit_budget = TOTAL_CONTEXT_BUDGET // len(top)
    hit_chars      = per_hit_budget

    results = []
    for score, payload in top:
        h   = payload.get("chunk_hash")
        doc = mongo_docs.get(h, {})
        results.append({
            "score": score,
            "chunk_hash":    h,
            "segment_role":  payload.get("segment_role"),
            "segment_index": payload.get("segment_index"),
            "source":        payload.get("source", ""),
            "title":         payload.get("title", ""),
            "url":           payload.get("url", ""),
            "pair_index":    payload.get("pair_index"),
            "has_code":      payload.get("has_code", False),
            "user_text":     _truncate(doc.get("user_text", ""),      hit_chars),
            "assistant_text":_truncate(doc.get("assistant_text", ""), hit_chars),
            "code_blocks":   doc.get("code_blocks", []),
        })

    print(f"[postprocessor] {len(results)} results | budget {per_hit_budget} chars/result")
    return results
