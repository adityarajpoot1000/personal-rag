import asyncio
import ollama
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))
from config import OLLAMA_SUMMARIZE_MODEL, SUMMARIZER_NUM_PREDICT, GROQ_MODEL
from prompts import SUMMARIZE_PROMPT

_ollama_client = ollama.AsyncClient()

# Lazy Groq client — only created if key exists
_groq_client = None

def _get_groq_key() -> str:
    keys_file = Path(__file__).parent.parent / ".api_keys"
    if not keys_file.exists():
        return ""
    for line in keys_file.read_text().splitlines():
        if line.startswith("GROQ_API_KEY="):
            return line.split("=", 1)[1].strip()
    return ""


def _get_groq_client():
    global _groq_client
    key = _get_groq_key()
    if not key:
        return None
    if _groq_client is None:
        from groq import AsyncGroq
        _groq_client = AsyncGroq(api_key=key)
    return _groq_client


def _format_chunks(results: list[dict]) -> str:
    parts = []
    for i, ctx in enumerate(results, 1):
        block = [f"[{i}] From: {ctx.get('title', '')}"]
        block.append(f"Q: {ctx.get('user_text', '')}")
        block.append(f"A: {ctx.get('assistant_text', '')}")
        parts.append("\n".join(block))
    return "\n\n".join(parts)


async def summarize_async(query: str, results: list[dict]) -> str:
    if not results:
        return "I couldn't find anything about this in your past conversations."

    chunks_text = _format_chunks(results)
    prompt = SUMMARIZE_PROMPT.format(query=query, chunks=chunks_text)
    messages = [{"role": "user", "content": prompt}]

    groq = _get_groq_client()

    if groq:
        try:
            import importlib, config as cfg
            importlib.reload(cfg)
            model = cfg.GROQ_MODEL
            response = await groq.chat.completions.create(
                model=model,
                messages=messages,
                max_tokens=SUMMARIZER_NUM_PREDICT,
                temperature=0.5,
            )
            answer = response.choices[0].message.content.strip()
            print(f"[generator] Groq ({model}) → {len(answer)} chars")
            return answer
        except Exception as e:
            print(f"[generator] Groq failed ({e}), falling back to Ollama")
            # reset client so key re-read next time
            _groq_client = None

    # Ollama fallback
    try:
        response = await _ollama_client.chat(
            model=OLLAMA_SUMMARIZE_MODEL,
            messages=messages,
            options={"temperature": 0.5, "num_predict": SUMMARIZER_NUM_PREDICT},
            think=False,
        )
        answer = response.message.content.strip()
        print(f"[generator] Ollama ({OLLAMA_SUMMARIZE_MODEL}) → {len(answer)} chars")
        return answer
    except Exception as e:
        print(f"[generator] Ollama failed ({e}) — returning raw chunks")
        return chunks_text


def summarize(query: str, results: list[dict]) -> str:
    return asyncio.run(summarize_async(query, results))
