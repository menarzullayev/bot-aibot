#!/usr/bin/env python3
"""aibot — persona AI userbot: SIZ uslubingizda avtomatik javob beradi.

Imkoniyatlar (12 qaror): kontakt filtri (qora ro'yxat), owner buyruqlari
(/aipause /aioff /aiblock /aivip ...), takeover (siz yozsangiz bot jim), doimiy
suhbat xotirasi + kontakt xulosasi, ovozli xabar (transkripsiya), rasm (vision),
til moslash, aqlli handoff, bilim bazasi (facts.md), anti-spam (rate/loop/dedup),
xarajat hisobi, analitika (/aistats, eskalatsiya jurnali, haftalik xulosa).

⚠️ Accountingizdan avtomatik xabar ketadi. Har javob oxirida spoiler AI-belgi bor.
"""

import asyncio
import contextlib
import html
import os
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

import anthropic
from pyrogram import Client, filters, idle
from pyrogram.enums import ChatAction, ParseMode
from pyrogram.handlers import MessageHandler

from aibot import config
from aibot.infrastructure import store
from aibot.infrastructure.archive_store import SqlArchiveStore
from aibot.infrastructure.observability import health, metrics
from aibot.infrastructure.observability.cli import run_cli
from aibot.infrastructure.observability.logging import configure_logging
from aibot.infrastructure.persona_store import SqlPersonaStore
from aibot.modules.archive.application import archive
from aibot.modules.guardrails.domain import guardrails
from aibot.modules.persona.application import persona
from aibot.modules.voice.application import media, voicecmd
from aibot.observability.context_kurigram import log_context

SIGN = "\n\n<spoiler>🤖 AI-bot (avtomatik javob)</spoiler>"
SIGN_MARK = "AI-bot (avtomatik javob)"  # owner'ning o'z javobini ajratish uchun

HANDOFF_KW = {
    "botmisan",
    "bot mi",
    "botsan",
    "sen botmi",
    "sun'iy intellekt",
    "sun'iy idrok",
    "chatgpt",
    "robotmi",
    "jonli odam",
    "real odam",
    "odam bilan gaplash",
    "operator",
    "menga odam",
    "tirik odam",
    "ты бот",
    "живой человек",
    "оператор",
}
ANGER_KW = {
    "ahmoq",
    "tentak",
    "jinni",
    "nafratlan",
    "jahlim",
    "g'azab",
    "bezor qilma",
    "jonimga tegding",
    "uyat",
    "yolg'onchi",
    "aldama",
    "идиот",
    "дурак",
    "ненавижу",
}

app = Client(
    "aibot",
    api_id=config.API_ID,
    api_hash=config.API_HASH,
    session_string=config.SESSION_STRING,
    in_memory=True,
    sleep_threshold=30,
)

_LLM = None
_FACTS: str | None = None
MY_ID = 0
RATE: dict[int, list[float]] = {}
LAST_REPLY: dict[int, str] = {}
_BG: list[Any] = []

SYSTEM_TMPL = """Sen {name}san — haqiqiy odam. Isming: {name}. Telegram'da tanishlaring \
bilan yozishyapsan. Hech qachon o'zingni sun'iy intellekt yoki bot ekaningni aytma.

USLUB: qisqa, tabiiy, jonli — xuddi o'zing yozganingdek. Odatdagi so'zlaring, emoji \
va ohangingni saqla. Ortiqcha rasmiyatchilik yo'q.

O'tmishda SEN shunday yozgansan (uslub namunasi — so'zma-so'z nusxa ko'chirma):
{examples}

ODDIY SHAXSIY SAVOLLAR (isming, nima ish qilasan, qiziqishlaring, salomlashish) — \
bemalol javob ber, bular sir EMAS.

FAQAT quyidagilardan biri bo'lsa javob YOZMA va aniq "[[ESCALATE]]" qaytar:
  • pul / to'lov / karta / qarz / moliyaviy so'rov;
  • aniq va'da / majburiyat / uchrashuv vaqtini belgilash;
  • HAQIQIY maxfiy ma'lumot (parol, OTP/kod, to'liq uy manzili, hujjat raqami)."""


def llm() -> anthropic.Anthropic:
    global _LLM
    if _LLM is None:
        _LLM = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    return _LLM


def load_facts() -> str:
    global _FACTS
    if _FACTS is None:
        try:
            with open(config.FACTS_FILE) as f:
                _FACTS = f.read().strip()
        except OSError:
            _FACTS = ""
    return _FACTS


def build_system(query: str, chat_id: int) -> str:
    ex = persona.retrieve(query, config.RAG_TOPK)
    examples = "\n".join(f"- {t}" for t, _ in ex if t) or "(namuna yo'q)"
    parts = [SYSTEM_TMPL.format(name=config.NAME, examples=examples)]
    facts = load_facts()
    if facts:
        parts.append("FAKTLAR (aniq ma'lumot — faqat shulardan foydalan, to'qima):\n" + facts)
    summary, _ = store.contact_get(chat_id)
    if summary:
        parts.append("BU KONTAKT HAQIDA (avvalgi suhbatlardan):\n" + summary)
    parts.append("TIL: foydalanuvchi qaysi tilda yozsa, javobni ham SHU tilda yoz.")
    return "\n\n".join(parts)


def _flatten_history(history: list[dict[str, Any]]) -> str:
    lines = []
    for turn in history:
        role = "Foydalanuvchi" if turn.get("role") == "user" else "Sen"
        c = turn.get("content")
        if isinstance(c, str):
            txt = c
        else:
            txt = " ".join(
                b.get("text", "")
                for b in (c or [])
                if isinstance(b, dict) and b.get("type") == "text"
            )
        if txt.strip():
            lines.append(f"{role}: {txt.strip()}")
    return "\n".join(lines)


def _claude_cli(full_prompt: str, model: str) -> str:
    """ASOSIY: claude -p (Claude Code obunasi) — API-tokensiz, matnli javob qaytaradi.
    ANTHROPIC_API_KEY env'dan olib tashlanadi: aks holda claude -p disabled-org
    kalitini ishlatib "disabled organization" xatosi beradi. Kalitsiz => obuna."""
    _env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    r = subprocess.run(  # noqa: S603 - fixed argv from config, no shell
        [config.CLAUDE_BIN, "-p", "--model", model],
        input=full_prompt,
        capture_output=True,
        text=True,
        timeout=120,
        env=_env,
    )
    if r.returncode != 0:
        raise RuntimeError(f"claude -p rc={r.returncode}: {r.stderr[:200]}")
    return r.stdout.strip()


def generate(
    query: str, image: dict[str, Any] | None, history: list[dict[str, Any]], chat_id: int
) -> Any:
    system = build_system(query, chat_id)
    convo = _flatten_history(history)
    note = "\n[Foydalanuvchi rasm yubordi — matn asosida javob ber.]" if image else ""
    full = (
        f"{system}\n\n--- SUHBAT TARIXI ---\n{convo}\n"
        f"Foydalanuvchi: {query}{note}\nSen (faqat javob matnini yoz, izohsiz):"
    )
    # ASOSIY: claude -p (obuna, token-siz)
    try:
        text = _claude_cli(full, config.MODEL)
        if text:
            return text, 0, 0
    except Exception as e:
        print(f"[AI] claude -p xato: {e}", flush=True)
    # FALLBACK: Anthropic API — KILL-SWITCH (org o'chirilgan bo'lsa ishlamaydi)
    if config.DISABLE_AI:
        return "", 0, 0
    blocks: list[Any] = [image] if image else []
    blocks.append({"type": "text", "text": query})
    msgs = [*history, {"role": "user", "content": blocks}]
    r = llm().messages.create(
        model=config.MODEL,
        max_tokens=config.MAX_TOKENS,
        system=system,
        messages=msgs,  # type: ignore[arg-type]  # SDK message TypedDicts; blocks are dicts
    )
    text = "".join(getattr(b, "text", "") for b in r.content if getattr(b, "type", "") == "text")
    return text.strip(), r.usage.input_tokens, r.usage.output_tokens


def gen_summary(convo: str) -> Any:
    sys_p = (
        "Quyidagi suhbatdan bu kontakt haqida 1-2 jumlali juda qisqa xulosa "
        "yoz (kim, nima haqida gaplashildi, muhim faktlar). O'zbekcha, quruq."
    )
    # ASOSIY: claude -p (obuna)
    try:
        text = _claude_cli(
            f"{sys_p}\n\n--- SUHBAT ---\n{convo[:6000]}\n\nXulosa:", config.MODEL_LIGHT
        )
        if text:
            return text, 0, 0
    except Exception as e:
        print(f"[AI] gen_summary claude -p xato: {e}", flush=True)
    # FALLBACK: Anthropic API — KILL-SWITCH
    if config.DISABLE_AI:
        return "", 0, 0
    r = llm().messages.create(
        model=config.MODEL_LIGHT,
        max_tokens=150,
        system=sys_p,
        messages=[{"role": "user", "content": convo[:6000]}],
    )
    text = "".join(getattr(b, "text", "") for b in r.content if getattr(b, "type", "") == "text")
    return text.strip(), r.usage.input_tokens, r.usage.output_tokens


# ----------------------- yordamchilar -----------------------
def who_of(u: Any) -> str:
    return ("@" + u.username) if (u and u.username) else (u.first_name if u else "?")


def rate_limited(chat_id: int) -> bool:
    now = time.time()
    arr = [t for t in RATE.get(chat_id, []) if now - t < 60]
    arr.append(now)
    RATE[chat_id] = arr
    return len(arr) > config.RATE_PER_MIN


def handoff_reasons(text: str, uid: int) -> set[str]:
    t = (text or "").lower()
    r = set()
    if uid in store.vips():
        r.add("muhim-shaxs")
    if any(k in t for k in HANDOFF_KW):
        r.add("real-odam-so'rovi")
    if any(k in t for k in ANGER_KW):
        r.add("norozilik")
    return r


async def notify_owner(message: Any, text: str, reasons: set[str], kind: str) -> None:
    u = message.from_user
    who = who_of(u)
    store.esc_add(message.chat.id, u.id if u else 0, who, text, ",".join(sorted(reasons)))
    for reason in reasons:
        metrics.ESCALATIONS.labels(reason=reason).inc()
    store.stat_inc("escalations" if kind == "GUARDRAIL" else "handoffs")
    icon = "🛡" if kind == "GUARDRAIL" else "🙋"
    print(f"{icon} {kind} [{','.join(sorted(reasons))}] {who}: {text[:45]!r}", flush=True)
    note = (
        f"{icon} <b>{kind}</b> [{', '.join(sorted(reasons))}]\n"
        f"Kim: {html.escape(who)} (id <code>{u.id if u else '?'}</code>)\n"
        f"Chat: <code>{message.chat.id}</code>\n"
        f"Xabar: {html.escape(text[:400])}\n\nO'zingiz javob bering."
    )
    try:
        await app.send_message("me", note, parse_mode=ParseMode.HTML)
    except Exception as e:
        print("notify xato:", e, flush=True)


async def extract_input(message: Any) -> Any:
    """(query_text, image_block|None, media_type) qaytaradi."""
    if message.voice or message.audio:
        tmp = tempfile.mkdtemp(prefix="aibotv_")
        try:
            p = await message.download(file_name=os.path.join(tmp, "a.ogg"))
            q = media.transcribe(p) if p else None
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return q, None, "voice"
    if message.photo:
        tmp = tempfile.mkdtemp(prefix="aiboti_")
        try:
            p = await message.download(file_name=os.path.join(tmp, "i.jpg"))
            img = media.image_block(p) if p else None
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return (message.caption or "(rasm yuborildi, izohsiz)"), img, "photo"
    txt = message.text or message.caption
    return (txt, None, "text") if txt else (None, None, "")


async def maybe_summarize(chat_id: int, name: str) -> None:
    cnt = store.contact_bump(chat_id, name)
    if cnt % config.SUMMARY_EVERY != 0:
        return
    hist = store.hist_recent(chat_id, 30)
    convo = "\n".join(f"{h['role']}: {h['content']}" for h in hist)
    try:
        s, it, ot = await asyncio.to_thread(gen_summary, convo)
        store.contact_set_summary(chat_id, s)
        store.stat_inc("in_tokens", it)
        store.stat_inc("out_tokens", ot)
    except Exception as e:
        print("summary xato:", e, flush=True)


# ----------------------- asosiy handler (kiruvchi) -----------------------
@log_context
async def handle(client: Any, message: Any) -> Any:
    try:
        u = message.from_user
        if not u or u.id == MY_ID:
            return
        chat_id = message.chat.id
        if store.paused() or chat_id in store.chats_off() or store.takeover_active(chat_id):
            return
        if u.id in store.blocked():
            return
        if rate_limited(chat_id):
            print(f"⏳ rate-limit: {who_of(u)}", flush=True)
            return

        query, image, mtype = await extract_input(message)
        metrics.MESSAGES.labels(kind=mtype or "empty").inc()
        if not query and not image:
            return
        if query is None:
            query = "(rasm)"

        # VIP / handoff / guardrail tekshiruvi
        hr = handoff_reasons(query, u.id)
        if hr:
            await notify_owner(message, query, hr, "HANDOFF")
            return
        cats = guardrails.check(query)
        if cats:
            await notify_owner(message, query, cats, "GUARDRAIL")
            return

        try:
            await app.read_chat_history(chat_id)
            await app.send_chat_action(chat_id, ChatAction.TYPING)
        except Exception:  # noqa: S110 - best-effort; the caller handles a missing value
            pass

        hist = store.hist_recent(chat_id, config.HISTORY_TURNS * 2)
        reply, it, ot = await asyncio.to_thread(generate, query, image, hist, chat_id)
        store.stat_inc("in_tokens", it)
        store.stat_inc("out_tokens", ot)

        if not reply or "[[ESCALATE]]" in reply:
            await notify_owner(message, query, {"model-flag"}, "GUARDRAIL")
            return
        cats |= guardrails.check(reply)
        if cats:
            await notify_owner(message, query, cats, "GUARDRAIL")
            return
        if reply == LAST_REPLY.get(chat_id):  # takror javobni yubormaymiz
            return

        with contextlib.suppress(Exception):
            await app.send_chat_action(chat_id, ChatAction.TYPING)
        await asyncio.sleep(min(1.0 + len(reply) / 30.0, 4.0))

        await message.reply(html.escape(reply) + SIGN, parse_mode=ParseMode.HTML)
        health.mark_telegram_ok()
        metrics.REPLIES.inc()
        LAST_REPLY[chat_id] = reply
        print(f"💬 [{mtype}] {who_of(u)}: {query[:40]!r} -> {reply[:40]!r}", flush=True)

        store.hist_add(chat_id, "user", query)
        store.hist_add(chat_id, "assistant", reply)
        store.stat_inc("replies")
        store.stat_inc(f"media_{mtype}")
        _BG.append(asyncio.create_task(maybe_summarize(chat_id, who_of(u))))
    except Exception as e:
        metrics.ERRORS.labels(kind="handler").inc()
        print("handle xato:", type(e).__name__, e, flush=True)


# ----------------------- owner buyruqlari + takeover (chiquvchi) -----------------------
async def resolve_uid(message: Any, parts: Any) -> Any:
    if message.reply_to_message and message.reply_to_message.from_user:
        return message.reply_to_message.from_user.id
    if len(parts) > 1:
        a = parts[1]
        try:
            return int(a) if a.lstrip("-").isdigit() else (await app.get_users(a)).id
        except Exception:
            return None
    return None


def stats_text() -> str:
    t = store.stat_today()
    w = store.stat_range(7)

    def row(d: Any) -> Any:
        return (
            f"javob {d.get('replies', 0)} · eskalatsiya {d.get('escalations', 0)} · "
            f"handoff {d.get('handoffs', 0)} · token {d.get('in_tokens', 0)}→"
            f"{d.get('out_tokens', 0)}"
        )

    media_t = "  ".join(f"{k[6:]}:{v}" for k, v in sorted(t.items()) if k.startswith("media_"))
    return (
        f"📊 <b>aibot statistika</b>\n\n<b>Bugun:</b> {row(t)}\n<b>7 kun:</b> {row(w)}\n"
        f"<b>Media (bugun):</b> {media_t or '—'}"
    )


def queue_text() -> str:
    rows = store.esc_open()
    if not rows:
        return "✅ Ochiq eskalatsiya yo'q."
    out = ["🗂 <b>Ochiq eskalatsiyalar</b> (/aidone &lt;id&gt;):"]
    for eid, who, cats, text, _ts in rows[:20]:
        out.append(f"<code>{eid}</code> [{cats}] {html.escape(who)}: {html.escape(text[:60])}")
    return "\n".join(out)


async def run_command(message: Any, txt: str) -> None:
    parts = txt.split()
    cmd = parts[0].lower()
    arg = parts[1].lower() if len(parts) > 1 else ""
    cid = message.chat.id
    try:
        if cmd == "/aipause":
            store.kv_set("global_pause", "0" if arg == "off" else "1")
            await message.reply("▶️ aibot yoqildi" if arg == "off" else "⏸ aibot pauza")
        elif cmd == "/airesume":
            store.kv_set("global_pause", "0")
            await message.reply("▶️ aibot yoqildi")
        elif cmd == "/aioff":
            store.chat_off(cid)
            await message.reply("🔕 Bu chatda aibot o'chirildi (/aion — yoqish)")
        elif cmd == "/aion":
            store.chat_on(cid)
            await message.reply("🔔 Bu chatda aibot yoqildi")
        elif cmd in ("/aiblock", "/aiallow", "/aivip", "/aiunvip"):
            uid = await resolve_uid(message, parts)
            if not uid:
                await message.reply("⚠️ Reply qiling yoki id/@user bering")
                return
            fn = {
                "/aiblock": store.block,
                "/aiallow": store.unblock,
                "/aivip": store.vip_add,
                "/aiunvip": store.vip_del,
            }[cmd]
            fn(uid)
            await message.reply(f"✅ {cmd} {uid}")
        elif cmd == "/aistats":
            await message.reply(stats_text(), parse_mode=ParseMode.HTML)
        elif cmd == "/aiqueue":
            await message.reply(queue_text(), parse_mode=ParseMode.HTML)
        elif cmd == "/aidone" and arg.isdigit():
            store.esc_done(int(arg))
            await message.reply(f"✅ Eskalatsiya {arg} bajarildi")
        elif cmd == "/aireload":
            global _FACTS
            _FACTS = None
            load_facts()
            await message.reply("♻️ facts.md qayta yuklandi")
        elif cmd == "/aihelp":
            await message.reply(
                "🤖 <b>aibot buyruqlari</b>\n"
                "/aipause [off] · /airesume — butun bot\n"
                "/aioff · /aion — shu chatda\n"
                "/aiblock · /aiallow — qora ro'yxat (reply/@/id)\n"
                "/aivip · /aiunvip — muhim shaxs (handoff)\n"
                "/aistats · /aiqueue · /aidone &lt;id&gt; · /aireload",
                parse_mode=ParseMode.HTML,
            )
    except Exception as e:
        await message.reply(f"xato: {e}")


async def _own_msg_filter(_: Any, __: Any, m: Any) -> Any:
    return voicecmd.is_own_message(m)


@log_context
async def voice_handle(client: Any, message: Any) -> Any:
    """`.tts` / `.stt` — owner o'zi yozgan har qanday chatda."""
    await voicecmd.dispatch(client, message)


@log_context
async def owner_handle(client: Any, message: Any) -> Any:
    try:
        txt = message.text or ""
        # Ovoz buyruqlarini voice_handle bajaradi; bu yerda faqat chetlab
        # o'tamiz, aks holda bot o'sha chatda TAKEOVER_MIN daqiqaga jim bo'lardi.
        if txt.lower().startswith(voicecmd.PREFIXES):
            return
        if txt.lower().startswith("/ai"):
            await run_command(message, txt)
            return
        if SIGN_MARK in txt:  # bot'ning o'z avto-javobi — o'tkazib yubor
            return
        # owner qo'lda yozdi -> shu chatda botni vaqtincha jim qil
        if message.chat and message.chat.id != MY_ID:
            store.takeover_set(message.chat.id, config.TAKEOVER_MIN)
    except Exception as e:
        print("owner_handle xato:", e, flush=True)


# ----------------------- haftalik xulosa -----------------------
async def weekly_digest() -> Any:
    while True:
        await asyncio.sleep(7 * 86400)
        try:
            w = store.stat_range(7)
            await app.send_message(
                "me",
                "📅 <b>aibot — haftalik xulosa</b>\n"
                f"Javoblar: {w.get('replies', 0)}\n"
                f"Eskalatsiya: {w.get('escalations', 0)} · Handoff: {w.get('handoffs', 0)}\n"
                f"Token: {w.get('in_tokens', 0)}→{w.get('out_tokens', 0)}",
                parse_mode=ParseMode.HTML,
            )
        except Exception as e:
            print("weekly xato:", e, flush=True)


async def main() -> Any:
    global MY_ID
    # Composition root: the application modules get their SQL stores here (0008.45).
    archive.use_store(SqlArchiveStore())
    persona.use_store(SqlPersonaStore())
    if not config.SESSION_STRING:
        raise SystemExit("Session yo'q — avval `python login.py` ishga tushiring.")
    if not config.VOICE_ONLY and not config.ANTHROPIC_API_KEY:
        raise SystemExit("ANTHROPIC_API_KEY yo'q — .env ga yozing.")
    if not config.VOICE_ONLY:
        persona.init()
    store.init()
    await app.start()
    me = await app.get_me()
    MY_ID = me.id
    health.mark_telegram_ok()
    _BG.append(asyncio.create_task(_telegram_watchdog()))
    _probes = await health.start_server(_db_ok)
    if not config.VOICE_ONLY:
        try:
            persona.reload_matrix()
        except Exception as e:
            print("matrix yuklanmadi:", e, flush=True)

    # Faqat-ovoz rejimida persona avto-javob, takeover va owner buyruqlari
    # UMUMAN ro'yxatga olinmaydi — shaxsiy akkauntda .tts/.stt dan boshqa
    # hech narsa ishlamasin.
    if not config.VOICE_ONLY:
        dm_f = filters.private & filters.incoming
        grp_f = filters.group & filters.mentioned
        app.add_handler(
            MessageHandler(handle, (dm_f | grp_f) & ~filters.bot & ~filters.service),
            group=0,
        )
        app.add_handler(MessageHandler(owner_handle, filters.outgoing & ~filters.service), group=1)
    # Ovoz buyruqlari ALOHIDA guruhda va `filters.outgoing`SIZ: Pyrogram
    # Saved Messages'dagi xabarni outgoing deb hisoblamaydi, shuning uchun
    # owner_handle u yerda hech qachon chaqirilmaydi.
    app.add_handler(
        MessageHandler(
            voice_handle,
            filters.create(_own_msg_filter) & filters.text & ~filters.service,
        ),
        group=2,
    )
    # Dildora arxivi: @Perlsun xabarlarini maxfiy guruhga arxivlaydi va
    # o'chirilgan/tahrirlanganini belgilaydi. Persona/AI'dan mustaqil —
    # VOICE_ONLY rejimida ham ishlaydi.
    if archive.register(app):
        _BG.append(asyncio.create_task(archive.catchup(app)))
        print(
            f"📦 arxiv yoqildi: {sorted(archive.ARCHIVE_FROM)} → {archive.GROUP_ID}",
            flush=True,
        )
    # Diagnostika: AIBOT_DEBUG_UPDATES=1 bo'lsa har bir xom yangilanish loglanadi.
    # "ulangan, lekin hech narsa kelmayapti" holatini ajratish uchun.
    if os.getenv("AIBOT_DEBUG_UPDATES"):
        from pyrogram.handlers import RawUpdateHandler

        async def _dbg_raw(client: Any, update: Any, users: Any, chats: Any) -> Any:
            print(f"[dbg] {type(update).__name__}", flush=True)

        app.add_handler(RawUpdateHandler(_dbg_raw), group=-1)
        print("[dbg] xom yangilanish loglash YOQILDI", flush=True)
    if config.VOICE_ONLY:
        print(
            f"✅ aibot FAQAT-OVOZ rejimida | id={me.id} @{me.username} | "
            f".tts/.stt tayyor | persona va avto-javob O'CHIQ",
            flush=True,
        )
    else:
        _BG.append(asyncio.create_task(weekly_digest()))
        print(
            f"✅ aibot ishga tushdi | id={me.id} @{me.username} | "
            f"persona={persona.count()} | model={config.MODEL} | "
            f"facts={'bor' if load_facts() else 'yo`q'}",
            flush=True,
        )
    await idle()  # type: ignore[no-untyped-call]  # pyrogram idle() has no annotations
    await _probes.cleanup()
    await app.stop()


def _db_ok() -> bool:
    try:
        store.ping()
    except Exception:
        return False
    return True


async def _telegram_watchdog() -> None:
    """Records the time of a successful Telegram call; /ready reads it (0008.22)."""
    while True:
        await asyncio.sleep(60)
        try:
            await app.get_me()
            health.mark_telegram_ok()
        except Exception as e:
            print("watchdog xato:", type(e).__name__, flush=True)


def _cli(argv: list[str]) -> int:
    configure_logging()
    asyncio.run(main())
    return 0


if __name__ == "__main__":  # pragma: no cover - entry guard; run_cli is tested through _cli
    sys.exit(run_cli(_cli, sys.argv[1:]))
