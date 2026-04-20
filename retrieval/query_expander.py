import asyncio
import json
import re
import sys
from pathlib import Path

import ollama

sys.path.append(str(Path(__file__).parent.parent))
from config import OLLAMA_QUERY_EXPAND_MODEL, NUM_QUERY_VARIANTS
from prompts import QUERY_EXPANDER_PROMPT

GROQ_EXPAND_MODEL = "llama-3.1-8b-instant"

_ollama_client = ollama.AsyncClient()
_groq_client   = None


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


def _parse_variants(raw: str, n: int) -> list[str]:
    raw = re.sub(r"```(?:json)?|```", "", raw).strip()
    match = re.search(r'\[.*?\]', raw, re.DOTALL)
    if not match:
        raise ValueError("no JSON array found")
    variants = json.loads(match.group())
    if not isinstance(variants, list):
        raise ValueError("not a list")
    return [v.strip() for v in variants if isinstance(v, str) and v.strip()][:n]


async def generate_queries(query: str, n: int = NUM_QUERY_VARIANTS) -> list[str]:
    prompt = QUERY_EXPANDER_PROMPT.format(n=n, query=query)
    messages = [{"role": "user", "content": prompt}]

    groq = _get_groq_client()
    if groq:
        try:
            r = await groq.chat.completions.create(
                model=GROQ_EXPAND_MODEL,
                messages=messages,
                max_tokens=300,
                temperature=0.4,
            )
            raw = r.choices[0].message.content.strip()
            variants = _parse_variants(raw, n)
            all_queries = [query] + variants
            print(f"[query_expander] Groq ({GROQ_EXPAND_MODEL}) → {len(all_queries)} queries: {all_queries}")
            return all_queries
        except Exception as e:
            print(f"[query_expander] Groq failed ({e}), falling back to Ollama")
            _groq_client = None

    try:
        response = await _ollama_client.chat(
            model=OLLAMA_QUERY_EXPAND_MODEL,
            messages=messages,
            options={"temperature": 0.4},
            think=False,
        )
        raw = response.message.content.strip()
        variants = _parse_variants(raw, n)
    except Exception as e:
        print(f"[query_expander] Ollama failed ({e}) — using original only")
        variants = []

    all_queries = [query] + variants
    print(f"[query_expander] Ollama ({OLLAMA_QUERY_EXPAND_MODEL}) → {len(all_queries)} queries: {all_queries}")
    return all_queries


if __name__ == "__main__":
    q = sys.argv[1] if len(sys.argv) > 1 else "what was the status of my job"
    print(asyncio.run(generate_queries(q)))
