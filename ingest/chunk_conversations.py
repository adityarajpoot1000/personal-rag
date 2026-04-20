import json
import uuid
import hashlib
from pathlib import Path
from dataclasses import dataclass, asdict
from dotenv import load_dotenv
load_dotenv()


@dataclass
class ConversationChunk:
    chunk_hash:     str
    source:         str
    url:            str
    title:          str
    exported_at:    str
    pair_index:     int
    total_pairs:    int
    user_text:      str
    assistant_text: str
    has_code:       bool
    code_blocks:    list
    images:         list


def _make_hash(source: str, title: str, pair_index: int, user_text: str, assistant_text: str = "") -> str:
    key = f"{source}|{title}|{pair_index}|{user_text[:120]}|{assistant_text[:120]}"
    return hashlib.sha256(key.encode()).hexdigest()


def flatten_content(content: list) -> tuple[str, list, list]:
    text_parts = []
    code_blocks = []
    images = []

    for block in content:
        btype = block.get('type')

        if btype == 'text':
            t = block.get('text', '').strip()
            if t:
                text_parts.append(t)

        elif btype == 'code':
            lang = block.get('language', 'unknown')
            code = block.get('text', '').strip()
            code_blocks.append({'language': lang, 'code': code})
            text_parts.append(f"```{lang}\n{code}\n```")

        elif btype == 'image':
            src = block.get('src', '')
            if src:
                images.append(src)
                text_parts.append(f"[IMAGE: {src}]")

    return '\n\n'.join(text_parts), code_blocks, images


def chunk_conversation(json_path: str) -> list[ConversationChunk]:
    data     = json.loads(Path(json_path).read_text(encoding='utf-8'))
    messages = data.get('messages', [])

    pairs = []
    i = 0
    while i < len(messages):
        user_msg = messages[i] if messages[i]['role'] == 'user' else None
        asst_msg = messages[i+1] if (
            i+1 < len(messages) and messages[i+1]['role'] == 'assistant'
        ) else None

        if user_msg and asst_msg:
            pairs.append((user_msg, asst_msg))
            i += 2
        else:
            i += 1

    total_pairs = len(pairs)
    chunks = []

    for idx, (user_msg, asst_msg) in enumerate(pairs):
        user_text, _,           user_imgs   = flatten_content(user_msg.get('content', []))
        asst_text, code_blocks, asst_imgs   = flatten_content(asst_msg.get('content', []))

        if not user_text.strip() and not asst_text.strip():
            continue

        chunk_hash = _make_hash(
            data.get('source', ''), data.get('title', ''), idx, user_text, asst_text
        )

        chunks.append(ConversationChunk(
            chunk_hash     = chunk_hash,
            source         = data.get('source', 'unknown'),
            url            = data.get('url', ''),
            title          = data.get('title', ''),
            exported_at    = data.get('exported_at', ''),
            pair_index     = idx,
            total_pairs    = total_pairs,
            user_text      = user_text,
            assistant_text = asst_text,
            has_code       = len(code_blocks) > 0,
            code_blocks    = code_blocks,
            images         = user_imgs + asst_imgs,
        ))

    print(f"[chunk_conv] {Path(json_path).name} → {len(chunks)} pairs")
    return chunks


def chunk_all_conversations(
    folder: str,
    out_path: str = "data/chunks/conversations.jsonl"
) -> list[ConversationChunk]:
    folder = Path(folder)
    jsons  = sorted(folder.rglob("*.json"))

    if not jsons:
        print(f"[chunk_conv] No JSON files found in {folder}")
        return []

    all_chunks = []
    for jf in jsons:
        try:
            all_chunks.extend(chunk_conversation(str(jf)))
        except Exception as e:
            print(f"[chunk_conv] Skipping {jf.name}: {e}")

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, 'w', encoding='utf-8') as f:
        for chunk in all_chunks:
            f.write(json.dumps(asdict(chunk), ensure_ascii=False) + '\n')

    print(f"\n[chunk_conv] Total: {len(all_chunks)} chunks → {out}")
    return all_chunks


if __name__ == "__main__":
    chunk_all_conversations("data/conversations", "data/chunks/conversations.jsonl")
