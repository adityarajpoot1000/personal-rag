import asyncio
import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent.parent))

from retrieval.query_expander import generate_queries
from retrieval.retriever      import retrieve_chunk_pool
from retrieval.reranker       import rerank
from retrieval.postprocessor  import postprocess
from retrieval.summarizer     import summarize, summarize_async


async def search_async(query: str) -> dict:
    queries = await generate_queries(query)
    pool    = await retrieve_chunk_pool(queries)
    ranked  = rerank(query, pool)
    results = postprocess(ranked)
    summary = await summarize_async(query, results)
    return {"summary": summary, "chunks": results}


def search(query: str) -> dict:
    return asyncio.run(search_async(query))


if __name__ == "__main__":
    import time
    query  = sys.argv[1] if len(sys.argv) > 1 else "how to make an MCP server"
    t0     = time.time()
    output = search(query)
    elapsed = time.time() - t0

    print(f"\n{'='*60}")
    print("SUMMARY")
    print('='*60)
    print(output["summary"])

    print(f"\n{'='*60}")
    print(f"RAW CHUNKS ({len(output['chunks'])} results)")
    print('='*60)
    for i, ctx in enumerate(output["chunks"], 1):
        print(f"\n[{i}] score={ctx['score']:.4f} | {ctx.get('title','')[:50]}")
        print(f"     Q: {ctx.get('user_text','')[:150]}")
        print(f"     A: {ctx.get('assistant_text','')[:150]}")

    print(f"\n⏱  Total: {elapsed:.2f}s")
