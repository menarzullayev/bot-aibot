"""Ovozli xabar (transkripsiya) va rasm (vision) yordamchilari.

- transcribe(path): ovoz/audio -> matn (faster-whisper, lazy-load, lokal/bepul).
- image_block(path): rasmni Claude vision uchun base64 content-blokga aylantiradi.

Ikkalasi ham ixtiyoriy: kerakli paket yo'q bo'lsa, None qaytaradi (tizim ishlayveradi).
"""

import base64
import os
from typing import Any

from aibot.config import WHISPER_MODEL

_WHISPER = None
_WHISPER_FAILED = False


def _whisper() -> Any:
    global _WHISPER, _WHISPER_FAILED
    if _WHISPER is None and not _WHISPER_FAILED:
        try:
            from faster_whisper import WhisperModel

            _WHISPER = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
        except Exception as e:
            print("whisper yo'q:", e, flush=True)
            _WHISPER_FAILED = True
    return _WHISPER


def transcribe(path: str) -> str | None:
    """Ovoz faylini matnga aylantiradi. Paket/xato bo'lsa None."""
    m = _whisper()
    if m is None:
        return None
    try:
        segments, _ = m.transcribe(path, beam_size=1)
        return " ".join(s.text for s in segments).strip() or None
    except Exception as e:
        print("transcribe xato:", e, flush=True)
        return None


_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


def image_block(path: str) -> dict[str, Any] | None:
    """Rasmni Claude messages API uchun image content-blokga aylantiradi."""
    try:
        ext = os.path.splitext(path)[1].lower()
        mt = _MIME.get(ext, "image/jpeg")
        with open(path, "rb") as f:
            data = base64.standard_b64encode(f.read()).decode()
        return {
            "type": "image",
            "source": {"type": "base64", "media_type": mt, "data": data},
        }
    except Exception as e:
        print("image_block xato:", e, flush=True)
        return None
