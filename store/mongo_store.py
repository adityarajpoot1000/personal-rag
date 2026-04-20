import sys
from pathlib import Path
from pymongo import MongoClient, UpdateOne

sys.path.append(str(Path(__file__).parent.parent))
from config import MONGO_URI, MONGO_DB, MONGO_COLLECTION

_client = None
_col    = None


def _get_col():
    global _client, _col
    if _col is None:
        _client = MongoClient(MONGO_URI)
        _col    = _client[MONGO_DB][MONGO_COLLECTION]
        _col.create_index("chunk_hash", unique=True)
    return _col


def upsert_chunks(chunks: list[dict]) -> int:
    col = _get_col()
    ops = [
        UpdateOne({"_id": c["chunk_hash"]}, {"$set": {**c, "_id": c["chunk_hash"]}}, upsert=True)
        for c in chunks
    ]
    result = col.bulk_write(ops)
    return result.upserted_count + result.modified_count


def get_chunk(chunk_hash: str) -> dict | None:
    col = _get_col()
    return col.find_one({"_id": chunk_hash})


def get_chunks(hashes: list[str]) -> dict[str, dict]:
    col  = _get_col()
    docs = col.find({"_id": {"$in": hashes}})
    return {d["_id"]: d for d in docs}
