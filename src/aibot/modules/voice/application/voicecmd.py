"""Ovoz buyruqlari — `.tts` (matn -> ovoz) va `.stt` (ovoz -> matn).

Faqat owner'ning chiquvchi xabarlarida ishlaydi: `main.py` dagi `owner_handle`
`dispatch()` ni chaqiradi. Nutq ishlovi lokal `kurigram-audio` Unix-socket
servisida bajariladi:

    TTS -> POST /tts/azure   (ovozlar: sardor, madina)
    STT -> POST /stt/aisha   (o'zbek tiliga moslangan)

Servis o'chiq bo'lsa yoki xato qaytarsa bot yiqilmaydi — buyruqqa qisqa
ogohlantirish yoziladi va buyruq xabari o'chirilmaydi.
"""

import contextlib
import json
import os
import tempfile
from typing import Any

import aiohttp

from aibot import config

PREFIXES = (".tts", ".stt")

VOICES = {"sardor", "madina", "male", "female"}
# Azure ishlamasa MMS'ga tushamiz; MMS boshqa nom kutadi va noma'lum nomni
# jimgina erkak ovoziga aylantiradi, shuning uchun aniq moslashtiramiz.
_MMS_VOICE = {"sardor": "male", "male": "male", "madina": "female", "female": "female"}
MAX_TTS_CHARS = 1500
MAX_STT_CHARS = 3800  # Telegram xabar chegarasi (4096) ostida
HTTP_TIMEOUT = 180.0

# Kirill -> o'zbek lotini. Azure/MMS ovozlari lotin yozuvini kutadi; kirill
# matn berilsa noto'g'ri o'qiydi.
_CYR = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "yo",
    "ж": "j",
    "з": "z",
    "и": "i",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "x",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "sh",
    "ъ": "ʼ",
    "ы": "i",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
    "ғ": "gʻ",
    "қ": "q",
    "ҳ": "h",
    "ў": "oʻ",
}


class AudioError(RuntimeError):
    """Audio servisga bog'liq, foydalanuvchiga ko'rsatiladigan xato."""


def is_own_message(message: Any) -> bool:
    """Xabarni owner o'zi yozganmi.

    `filters.outgoing` ishlatib BO'LMAYDI: Pyrogram Saved Messages'ga yozilgan
    xabarni `outgoing=False` deb belgilaydi (o'z hujjatida shunday), shuning
    uchun aynan eng ko'p sinaladigan joyda buyruq hech qachon ishlamas edi.
    `from_user.is_self` esa Saved Messages'da ham, oddiy chatda ham to'g'ri.
    """
    u = getattr(message, "from_user", None)
    return bool(u is not None and getattr(u, "is_self", False))


def to_latin(text: str) -> str:
    """Kirill matnni o'zbek lotiniga o'giradi. Kirill bo'lmasa — o'zgarishsiz."""
    if not any(c.lower() in _CYR for c in text):
        return text
    out = []
    for ch in text:
        low = ch.lower()
        if low not in _CYR:
            out.append(ch)
            continue
        rep = _CYR[low]
        out.append(rep if ch == low else rep.capitalize())
    return "".join(out)


def parse(text: str) -> tuple[str, str, str]:
    """`.tts madina salom` -> ("tts", "madina", "salom").

    Prefiks aniq taqqoslanadi: birinchi so'z `.tts`/`.stt` bo'lmasa ("", "", "")
    qaytadi, ya'ni `.ttsfoo` buyruq deb qabul qilinmaydi.
    """
    parts = text.strip().split(maxsplit=1)
    if not parts or parts[0].lower() not in PREFIXES:
        return "", "", ""
    cmd = parts[0][1:].lower()
    rest = parts[1].strip() if len(parts) > 1 else ""
    voice = config.TTS_VOICE
    if cmd == "tts" and rest:
        first, _, tail = rest.partition(" ")
        if first.lower() in VOICES:
            voice = first.lower()
            rest = tail.strip()
    return cmd, voice, rest


def _short_err(body: str) -> str:
    try:
        detail = json.loads(body).get("detail")
    except Exception:
        detail = None
    return str(detail or body)[:150]


async def _post(route: str, payload: dict[str, Any]) -> dict[str, Any]:
    """kurigram-audio servisiga Unix-socket orqali so'rov."""
    sock = config.AUDIO_SOCK
    if not os.path.exists(sock):  # noqa: ASYNC240 - one stat call on a local path, not network I/O
        raise AudioError("audio servis ishlamayapti (socket topilmadi)")
    timeout = aiohttp.ClientTimeout(total=None, connect=HTTP_TIMEOUT, sock_read=HTTP_TIMEOUT)
    async with (
        aiohttp.ClientSession(connector=aiohttp.UnixConnector(path=sock), timeout=timeout) as c,
        c.post(f"http://kurigram-audio{route}", json=payload, allow_redirects=False) as r,
    ):
        body = await r.read()
        if r.status >= 400:
            raise AudioError(_short_err(body.decode(r.charset or "utf-8", errors="replace")))
        data: dict[str, Any] = json.loads(body)
        return data


async def _synthesize(text: str, voice: str) -> dict[str, Any]:
    """Matnni ovozga o'giradi: avval Azure, u ishlamasa MMS (lokal, bepul).

    Azure kaliti muddati o'tsa ham `.tts` ishlashda davom etadi.
    """
    payload = {"text": text, "format": "ogg"}
    try:
        return await _post("/tts/azure", {**payload, "voice": voice})
    except AudioError as e:
        print(f"voicecmd: azure ishlamadi ({e}) -> MMS", flush=True)
        return await _post("/tts/mms", {**payload, "voice": _MMS_VOICE.get(voice, "male")})


async def _warn(message: Any, text: str) -> None:
    try:
        await message.reply(f"⚠️ {text}")
    except Exception as e:
        print("voicecmd warn xato:", e, flush=True)


async def _delete(message: Any) -> None:
    try:
        await message.delete()
    except Exception as e:
        print("voicecmd delete xato:", e, flush=True)


def _unlink(path: str) -> None:
    with contextlib.suppress(OSError):
        os.unlink(path)


async def _cmd_tts(client: Any, message: Any, voice: str, rest: str) -> None:
    reply = message.reply_to_message
    src = rest or (reply and (reply.text or reply.caption)) or ""
    text = src.strip()
    if not text:
        await _warn(message, "matn yo'q — xabarga reply qiling yoki `.tts <matn>` yozing")
        return
    if len(text) > MAX_TTS_CHARS:
        await _warn(message, f"matn juda uzun ({len(text)} > {MAX_TTS_CHARS} belgi)")
        return

    res = await _synthesize(to_latin(text), voice)
    path = res.get("path")
    if not path or not os.path.exists(path):  # noqa: ASYNC240 - one stat call on a local path, not network I/O
        await _warn(message, "ovoz fayli yaratilmadi")
        return
    try:
        await client.send_voice(
            message.chat.id, path, reply_to_message_id=reply.id if reply else None
        )
    finally:
        _unlink(path)
    await _delete(message)


async def _cmd_stt(client: Any, message: Any) -> None:
    reply = message.reply_to_message
    if not (reply and (reply.voice or reply.audio or reply.video_note)):
        await _warn(message, "ovozli xabarga reply qiling")
        return

    with tempfile.TemporaryDirectory() as tmp:
        path = await reply.download(file_name=os.path.join(tmp, "in.ogg"))
        if not path:
            await _warn(message, "faylni yuklab bo'lmadi")
            return
        res = await _post("/stt/aisha", {"path": path})

    text = (res.get("text") or "").strip()
    if not text:
        await _warn(message, "nutq aniqlanmadi")
        return
    if len(text) > MAX_STT_CHARS:
        text = text[:MAX_STT_CHARS] + " …"
    await reply.reply(f"🎙 {text}")
    await _delete(message)


async def dispatch(client: Any, message: Any) -> bool:
    """Ovoz buyrug'ini bajaradi.

    Prefiks mos kelsa doim True qaytaradi (xato bo'lganda ham) — shunda
    `owner_handle` erta chiqadi va takeover yoqilmaydi.
    """
    cmd, voice, rest = parse(message.text or "")
    if not cmd:
        return False
    try:
        if cmd == "tts":
            await _cmd_tts(client, message, voice, rest)
        else:
            await _cmd_stt(client, message)
    except AudioError as e:
        await _warn(message, str(e))
    except Exception as e:
        print("voicecmd xato:", e, flush=True)
        await _warn(message, f"xato: {str(e)[:120]}")
    return True
