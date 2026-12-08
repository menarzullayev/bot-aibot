# aibot — persona AI userbot

Sizning Telegram accountingiz nomidan, **siz uslubingizda** avtomatik javob beradigan AI
yordamchi. DM'da hamma kishiga, guruhda esa sizni @mention qilsa yoki xabaringizga reply
qilsa javob beradi. Python 3.14, Kurigram (MTProto), uv.

## Qarorlar

| # | Mavzu | Tanlov |
|---|-------|--------|
| 1 | LLM | Claude (`AIBOT_MODEL`, default `claude-sonnet-4-6`) |
| 2 | Uslub | Persona + RAG: sizning xabarlaringizdan o'xshashini topib namuna beradi |
| 3 | Identifikatsiya | Sizning accountingiz (yashirin: AI ekani aytilmaydi) |
| 4 | Rejim | To'liq avto-javob |
| 5 | Qamrov | DM + guruhda mention/reply |
| 6 | Manba | Siz yozgan xabarlar va ularning kontekst (Q→A) |
| 7 | Guardrail | pul · va'da · maxfiy: javob yo'q, sizga signal |

## Xavfsizlik

Accountingizdan nazoratsiz xabar ketadi. Himoya:
- Guardrail: pul/to'lov, va'da/uchrashuv, maxfiy (parol/kod/manzil) mavzulari aniqlansa, bot
  javob **bermaydi**, Saved Messages'ga signal yuboradi.
- Ikki qatlam: kalit-so'z filtri (`guardrails`) va Claude'ga `[[ESCALATE]]` ko'rsatmasi.
- AI javoblari persona korpusiga qo'shilmaydi.

Javoblarni dastlab tez-tez kuzating; ishonch ortgach tinch qoldiring.

## O'rnatish

```bash
UV_PROJECT_ENVIRONMENT=venv uv sync --frozen --no-dev   # torch CPU indeksidan (pyproject.toml)
cp .env.example .env                                    # maydonlarni to'ldiring
venv/bin/python -m aibot.runtime.login                  # alohida session -> session.txt
venv/bin/python -m aibot.modules.persona.application.build_persona   # uslub korpusi (bir marta)
venv/bin/python -m aibot.runtime.main                   # ishga tushirish
```

Overlap-rejimda `build_persona` ni keyin embedding bilan to'ldirish:
`venv/bin/python -m aibot.modules.persona.application.embed`.

`build_persona` va `main` ni **bir vaqtda** ishlatmang (bitta session). Doimiy ishlatish uchun
`aibot.service` (systemd) namunasi.

## Fayllar

- `src/aibot/runtime/main.py`: userbot handlerlari, Claude javob generatsiyasi, guardrail.
- `src/aibot/modules/persona/`: korpus (SQLite) va RAG izlash (embedding yoki token-overlap zaxira).
- `src/aibot/modules/guardrails/domain/guardrails.py`: javob berilmaydigan mavzular.
- `src/aibot/modules/archive/`, `src/aibot/modules/voice/`: arxiv va ovoz.
- `src/aibot/config.py`: sozlamalar.

## Monitoring (ixtiyoriy)

- `HC_PING_KEY`: Healthchecks.io; har ishga tushirishda `bot-aibot-bot` check'iga ping.
- `SENTRY_DSN`: faqat xatolar, token va shaxsiy ma'lumotisiz.
- `AIBOT_LANG`: monitoring xabari tili (uz, ru, en).

## Tekshiruvlar

```bash
uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest -q
```

## Litsenziya

Proprietary. Qarang: `LICENSE`. Xavfsizlik: `SECURITY.md`.
