"""Persona korpusi + RAG izlash (qaror #2, #6).

Korpus = SIZ o'tmishda yozgan xabarlar (+ ularni keltirib chiqargan oldingi xabar).
RAG: kiruvchi savolga eng o'xshash o'tmish javoblaringiz topilib, Claude'ga
"shu uslubda yoz" deb namuna sifatida beriladi.

Embedding (sentence-transformers) bo'lmasa — token-overlap zaxira izlash ishlaydi.
"""

from typing import Any

import numpy as np

from aibot.config import EMBED_MODEL, RAG_TOPK
from aibot.modules.persona.application.ports import PersonaStore

_EMB = None
_EMB_FAILED = False
_MAT: np.ndarray | None = None
_IDS: list[int] = []
_TEXTS: list[tuple[str, str]] = []  # (my_text, ctx)


_store: PersonaStore | None = None


def use_store(store: PersonaStore) -> None:
    global _store
    _store = store


def _s() -> PersonaStore:
    if _store is None:
        raise RuntimeError("persona store is not configured (runtime calls use_store)")
    return _store


def init() -> None:
    _s().create_schema()


def add(chat_id: int, ts: int, my_text: str, ctx: str) -> None:
    _s().insert(chat_id, ts, my_text, ctx)


def clear() -> None:
    """Korpusni tozalaydi (build_persona qayta-qurishi takror yozmasligi uchun)."""
    _s().delete_all()


def count() -> int:
    return _s().count()


def latest_texts(limit: int) -> list[str]:
    """Eng so'nggi yig'ilgan xabarlar (ko'rsatish uchun)."""
    return _s().latest_texts(limit)


# ----------------------- embedding -----------------------
def _embedder() -> Any:
    global _EMB, _EMB_FAILED
    if _EMB is None and not _EMB_FAILED:
        try:
            from sentence_transformers import SentenceTransformer

            _EMB = SentenceTransformer(EMBED_MODEL)
        except Exception as e:  # model/paket yo'q -> zaxira rejim
            print("embedder yo'q, overlap-rejim:", e, flush=True)
            _EMB_FAILED = True
    return _EMB


def embed(texts: list[str]) -> np.ndarray:
    m = _embedder()
    if m is None:
        raise RuntimeError("embedder unavailable")
    return np.asarray(m.encode(texts, normalize_embeddings=True), dtype=np.float32)


def build_embeddings(batch: int = 128) -> int:
    """emb=NULL bo'lgan qatorlarga embedding hisoblaydi. Qaytaradi: yangilanganlar soni."""
    m = _embedder()
    if m is None:
        return 0
    rows = _s().rows_without_embedding()
    done = 0
    for i in range(0, len(rows), batch):
        chunk = rows[i : i + batch]
        vecs = embed([r[1] for r in chunk])
        _s().set_embeddings(
            [
                (rid, np.asarray(v, dtype=np.float32).tobytes())
                for (rid, _), v in zip(chunk, vecs, strict=False)
            ]
        )
        done += len(chunk)
    reload_matrix()
    return done


def reload_matrix() -> None:
    global _MAT, _IDS, _TEXTS
    rows = _s().rows_with_embedding()
    _IDS = [r[0] for r in rows]
    _TEXTS = [(r[1], r[2] or "") for r in rows]
    _MAT = np.vstack([np.frombuffer(r[3], dtype=np.float32) for r in rows]) if rows else None


def _overlap(query: str, k: int) -> list[tuple[str, str]]:
    """Zaxira: token-kesishish bo'yicha eng o'xshash javoblar (embeddingsiz)."""
    rows = _s().all_texts()
    qt = set(query.lower().split())
    if not qt:
        return [(r[0], r[1] or "") for r in rows[:k]]

    def sc(row: Any) -> Any:
        toks = set((str(row[0]) + " " + str(row[1] or "")).lower().split())
        return len(qt & toks)

    rows.sort(key=sc, reverse=True)
    return [(r[0], r[1] or "") for r in rows[:k]]


def retrieve(query: str, k: int = RAG_TOPK) -> list[tuple[str, str]]:
    """Kiruvchi savolga eng o'xshash o'tmish (my_text, ctx) namunalarini qaytaradi."""
    global _MAT
    try:
        if _MAT is None:
            reload_matrix()
        if _MAT is not None:
            qv = embed([query])[0]
            sims = _MAT @ qv
            idx = np.argsort(-sims)[:k]
            return [_TEXTS[i] for i in idx]
    except Exception as e:
        print("retrieve embedding xato, overlap:", e, flush=True)
    return _overlap(query, k)
