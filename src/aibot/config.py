"""aibot konfiguratsiyasi — persona AI userbot (siz uslubida javob beradi).

Maxfiy qiymatlar (session, API kalit) kod ichida EMAS — env yoki session.txt orqali:
  export ANTHROPIC_API_KEY="sk-ant-..."
  python login.py            # -> session.txt yaratadi (alohida login, modbot bilan to'qnashmaydi)
"""

import os

# Repository root (this file is src/aibot/config.py): .env, aibot.db and facts.md live there.
_HERE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _load_dotenv() -> None:
    """`.env` faylidan KEY=VALUE larni o'qib os.environ ga qo'yadi (qo'shimcha paketsiz).

    Allaqachon o'rnatilgan env qiymatlari ustun (ularni bosib o'tirmaydi).
    """
    path = os.path.join(_HERE, ".env")
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and k not in os.environ:
                    os.environ[k] = v
    except OSError:
        pass


_load_dotenv()

# Telegram (modbot bilan bir xil ilova — bu maxfiy emas)
API_ID = 3847382
API_HASH = os.getenv("TELEGRAM_API_HASH", "")  # moved to .env (secret)


def _load_session() -> str:
    s = os.getenv("AIBOT_SESSION", "").strip()
    if s:
        return s
    try:
        with open(os.path.join(_HERE, "session.txt")) as f:
            return f.read().strip()
    except OSError:
        return ""


SESSION_STRING = _load_session()

# Claude (bulutli LLM — qaror #1)
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
# Kill-switch: Anthropic org o'chirilganda token-chaqiruvni butunlay to'xtatadi.
# 1/true/yes/on => AI javob berilmaydi (generate/gen_summary bo'sh qaytaradi),
# bot ishlashda davom etadi lekin disabled-org'ga so'rov ketmaydi. Teskari: 0.
DISABLE_AI = os.getenv("DISABLE_AI", "").strip().lower() in ("1", "true", "yes", "on")
MODEL = os.getenv("AIBOT_MODEL", "claude-sonnet-5")  # ASOSIY: claude -p (obuna)
CLAUDE_BIN = os.getenv("CLAUDE_BIN", "/home/nsn/.local/bin/claude")  # `claude -p` binari
MAX_TOKENS = 400

# Persona / RAG (qaror #2, #6)
DB_PATH = os.getenv("AIBOT_DB", os.path.join(_HERE, "aibot.db"))
EMBED_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"  # uz/ru/en uchun
RAG_TOPK = 12
HISTORY_TURNS = 8  # suhbat xotirasi (juftliklar)

# Persona egasi (javoblarda ishlatiladi)
NAME = os.getenv("AIBOT_NAME", "Saidmurod")

# Kengaytmalar (12 qaror)
MODEL_LIGHT = os.getenv("AIBOT_MODEL_LIGHT", "claude-haiku-4-5-20251001")  # xulosa uchun
WHISPER_MODEL = os.getenv("AIBOT_WHISPER", "base")  # ovoz transkripsiya (faster-whisper)
FACTS_FILE = os.getenv("AIBOT_FACTS", os.path.join(_HERE, "facts.md"))  # bilim bazasi
RATE_PER_MIN = int(os.getenv("AIBOT_RATE", "6"))  # bitta chatga daqiqada max javob
TAKEOVER_MIN = int(os.getenv("AIBOT_TAKEOVER_MIN", "10"))  # owner yozsa necha daqiqa jim
SUMMARY_EVERY = int(os.getenv("AIBOT_SUMMARY_EVERY", "15"))  # har N xabarda kontakt xulosasi

# Ovoz buyruqlari (.tts / .stt) — lokal kurigram-audio Unix-socket servisi.
# aibot TIZIM servisi sifatida ishlaydi va uning muhitida XDG_RUNTIME_DIR yo'q,
# shuning uchun socket yo'lini UID'dan hisoblaymiz (kurigram-mcp'ning klienti
# XDG_RUNTIME_DIR ga tayangani uchun bu yerda ishlatilmaydi).
AUDIO_SOCK = os.getenv("KURIGRAM_AUDIO_SOCK", f"/run/user/{os.getuid()}/kurigram-audio.sock")
TTS_VOICE = os.getenv("AIBOT_TTS_VOICE", "sardor")  # default ovoz: sardor|madina

# Faqat-ovoz rejimi: persona avto-javob, takeover va owner buyruqlari YOQILMAYDI,
# faqat .tts/.stt ishlaydi. Shaxsiy asosiy akkauntda ishlatish uchun — u yerda
# bot odamlarga o'zi javob berib yuborishi kerak emas. ANTHROPIC_API_KEY ham
# talab qilinmaydi (ovoz ishlovi lokal servisda bajariladi).
VOICE_ONLY = os.getenv("AIBOT_VOICE_ONLY", "").strip().lower() in ("1", "true", "yes", "on")
