# aibot — Persona AI userbot

Sizning Telegram accountingiz nomidan, **siz uslubingizda** avtomatik javob beradigan
AI yordamchi. DM'da hamma kishiga, guruhda esa sizni @mention qilsa yoki xabaringizga
reply qilsa javob beradi.

## Qarorlar (CTO)
| # | Mavzu | Tanlov |
|---|-------|--------|
| 1 | LLM | **Claude API** (`claude-sonnet-4-6`, sozlanadi) |
| 2 | Uslub | **Persona + RAG** (sizning xabarlaringizdan o'xshashini topib namuna beradi) |
| 3 | Identifikatsiya | **Sizning accountingiz** (yashirin — AI ekani aytilmaydi) |
| 4 | Rejim | **To'liq avto-javob** |
| 5 | Qamrov | **DM** + **guruhda mention/reply** |
| 6 | Manba | **Siz** yozgan xabarlar + ularning **konteksti** (Q→A) |
| 7 | Guardrail | **pul · va'da · maxfiy** → javob bermaydi, sizga signal |
| 8 | Arxitektura | **Alohida loyiha** (`aibot/`) |

## ⚠️ Xavfsizlik
Sizning accountingizdan **nazoratsiz** xabar ketadi. Himoya:
- **Guardrail** — pul/to'lov, va'da/majburiyat/uchrashuv, maxfiy (parol/kod/manzil)
  mavzulari aniqlansa, bot javob **bermaydi**, balki **Saved Messages**'ga signal yuboradi.
- Ikki qatlam: kalit-so'z filtri (`guardrails.py`) + Claude'ga `[[ESCALATE]]` ko'rsatmasi.
- AI javoblari persona korpusiga **qo'shilmaydi** (o'z-o'zini taqlid qilib buzilmasligi uchun).

Javoblarni dastlab tez-tez kuzating; ishonch ortgach tinch qoldiring.

## O'rnatish
> Bu tizimda `python` emas, **`python3`** / **`venv/bin/python`** ishlating.

```bash
python3 -m venv venv

# CPU-only torch (GPU CUDA wheel'lari ~bir necha GB — kerak EMAS):
venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
venv/bin/pip install -r requirements.txt

venv/bin/python login.py        # ALOHIDA session (modbot bilan to'qnashmaydi) -> session.txt
# .env ga ANTHROPIC_API_KEY ni yozing (yoki: export ANTHROPIC_API_KEY=sk-ant-...)
venv/bin/python build_persona.py # uslub korpusini yig'ish (bir marta, tarixdan)
venv/bin/python main.py          # ishga tushirish
```

Agar `build_persona.py` ni sentence-transformers'siz ishlatgan bo'lsangiz (overlap-rejim),
keyin embedding'ni qayta crawl'siz to'ldirish: `venv/bin/python embed.py`.

## Fayllar
- `main.py` — userbot handlerlari + Claude javob generatsiyasi + guardrail.
- `persona.py` — korpus (SQLite) + RAG izlash (embedding yoki token-overlap zaxira).
- `build_persona.py` — tarixdan SIZ yozgan xabarlarni yig'ib korpus quradi.
- `guardrails.py` — javob berilmaydigan mavzular.
- `login.py` — alohida session yaratish.
- `config.py` — sozlamalar (kalit/sessiya env/fayl orqali — kodda maxfiylik yo'q).

## Sozlash (env)
- `ANTHROPIC_API_KEY` — Claude kaliti (**majburiy**).
- `AIBOT_MODEL` — model (default `claude-sonnet-4-6`; sifat uchun `claude-opus-4-8`).
- `AIBOT_NAME` — persona egasi ismi (javob ohangi uchun).
- `AIBOT_SESSION` — session string (yoki `session.txt`).

## Eslatma
`build_persona.py` va `main.py` ni **bir vaqtda** ishlatmang (bitta session). Avval
korpus yig'ing, keyin botni ishga tushiring. `systemd` bilan doimiy ishlatish modbot'dagi
`modbot.service` namunasiga o'xshash.
