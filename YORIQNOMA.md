# aibot — To'liq Yo'riqnoma

Persona AI userbot: sizning Telegram accountingiz (@NarzullayevS) nomidan, **siz
uslubingizda** avtomatik javob beradi. DM'da hammaga, guruhda esa sizni @mention
qilsa yoki xabaringizga reply qilsa. Har javob oxirida yashirin (spoiler) AI-belgi.

---

## 1. Tezkor boshqaruv (eng kerakli)

```bash
sudo systemctl status aibot      # holati
sudo systemctl restart aibot     # qayta yoqish (sozlama/kod o'zgartirgach)
sudo systemctl stop aibot        # to'xtatish
sudo systemctl start aibot       # yoqish
journalctl -u aibot -f           # jonli log (Ctrl+C — chiqish)
```

Bot **systemd xizmati** — kompyuter o'chib-yongach o'zi ishga tushadi.

---

## 2. Owner buyruqlari (Saved Messages'da yozing)

| Buyruq | Vazifa |
|--------|--------|
| `/aipause` | butun botni to'xtatish |
| `/aipause off` yoki `/airesume` | qayta yoqish |
| `/aioff` | **shu chatda** botni o'chirish |
| `/aion` | shu chatda yoqish |
| `/aiblock` | foydalanuvchini bloklash (reply yoki `/aiblock @user` / `id`) |
| `/aiallow` | blokdan chiqarish |
| `/aivip` | muhim shaxs (bot javob bermaydi, sizga signal) |
| `/aiunvip` | muhim shaxsdan olib tashlash |
| `/aistats` | statistika (bugun/7-kun: javob, eskalatsiya, token, media) |
| `/aiqueue` | ochiq eskalatsiyalar ro'yxati |
| `/aidone <id>` | eskalatsiyani "bajarildi" deb belgilash |
| `/aireload` | `facts.md` ni qayta yuklash |
| `/aihelp` | buyruqlar ro'yxati |

> Buyruqlarni **Saved Messages** (o'zingizga) yozgan ma'qul — boshqa chatda yozsangiz
> tasdiq-javob o'sha chatga ketadi.

---

## 3. Avtomatik imkoniyatlar (12 ta)

1. **Kontakt filtri** — hammaga javob, lekin bloklanganlar (`/aiblock`) bundan mustasno.
2. **Takeover** — biror chatga **o'zingiz** yozsangiz, bot o'sha yerda **10 daqiqa jim**
   bo'ladi (siz aralashganini sezadi).
3. **Doimiy xotira** — suhbatlar SQLite'da saqlanadi (restartda yo'qolmaydi) + har **15
   xabarda** kontakt haqida qisqa xulosa (kim, nima haqida gaplashilgan).
4. **Ovozli xabar** — voice → matnga aylantiriladi (Whisper) → matnli javob.
5. **Rasm** — Claude vision rasmni ko'rib mazmunan javob beradi.
6. **Til moslash** — odam qaysi tilda yozsa (uz/ru/en), bot ham shu tilda javob beradi.
7. **24/7** — har vaqt javob beradi.
8. **Aqlli handoff** — bot javob bermay **sizga topshiradi** quyidagi holatlarda:
   - "sen botmisan / real odam kerak / operator" desa;
   - jahli chiqsa / so'kinsa / norozilik bildirsa;
   - **muhim shaxs** (`/aivip`) yozsa.
9. **Bilim bazasi** — `facts.md` faylga ish ma'lumotlaringizni yozsangiz (narx, xizmat,
   ish vaqti), bot aniq javob beradi, to'qimaydi.
10. **Anti-spam** — bitta chatga daqiqada ≤6 javob; bot-bilan-bot cheksiz suhbati
    oldini olinadi; bir xil javob takrorlanmaydi; FloodWait hurmat qilinadi.
11. **Xarajat hisobi** — har javob token soni yoziladi (`/aistats` da ko'rinadi).
12. **Analitika** — suhbat jurnali, `/aistats`, eskalatsiya jurnali (`/aiqueue`),
    haftalik xulosa (Saved Messages'ga).

### Guardrail (xavfsizlik)
Bot quyidagi mavzularda **javob bermaydi**, sizga signal beradi (Saved Messages):
**pul/to'lov/qarz**, **aniq va'da/uchrashuv vaqti**, **maxfiy ma'lumot (parol/kod/manzil/hujjat)**.

---

## 4. Bilim bazasi (facts.md)

`/home/nsn/Telegram/aibot/facts.md` fayl yarating va faktlarni yozing, masalan:

```markdown
- Ism: Saidakbar
- Kasb: dasturchi (backend)
- Ish vaqti: 9:00–18:00, dam — yakshanba
- Xizmat narxi: kelishuv asosida
- Loyiham: uzdevcommunity hamjamiyati
```

So'ng: Saved Messages'da `/aireload`. Bot endi shu aniq ma'lumotlarni beradi.

---

## 5. Sozlamalar (.env)

`/home/nsn/Telegram/aibot/.env` (maxfiy — `.gitignore`'da):

```ini
ANTHROPIC_API_KEY=sk-ant-...     # Claude kaliti (MAJBURIY)
AIBOT_MODEL=claude-sonnet-4-6    # arzon+tez | sifat uchun: claude-opus-4-8
AIBOT_NAME=Saidakbar             # bot o'zini shu nom bilan tanishtiradi
```

O'zgartirgach: `sudo systemctl restart aibot`.

### Qo'shimcha sozlamalar (config.py / env)
| O'zgaruvchi | Default | Ma'no |
|-------------|---------|-------|
| `AIBOT_MODEL_LIGHT` | claude-haiku-4-5 | xulosa uchun arzon model |
| `AIBOT_WHISPER` | base | ovoz transkripsiya modeli (tiny/base/small) |
| `AIBOT_RATE` | 6 | bitta chatga daqiqada max javob |
| `AIBOT_TAKEOVER_MIN` | 10 | siz yozsangiz necha daqiqa jim |
| `AIBOT_SUMMARY_EVERY` | 15 | har N xabarda kontakt xulosasi |
| `AIBOT_FACTS` | facts.md | bilim bazasi fayli yo'li |

---

## 6. Persona korpusini yangilash

Yangi uslubingizni qo'shish uchun (vaqti-vaqti bilan):

```bash
cd /home/nsn/Telegram/aibot
sudo systemctl stop aibot                 # session to'qnashmasligi uchun
venv/bin/python build_persona.py          # qayta yig'adi (eskisini almashtiradi)
sudo systemctl start aibot
```

### build_persona sozlamalari (env)
| O'zgaruvchi | Default | Ma'no |
|-------------|---------|-------|
| `AIBOT_MINE` | 500 | har chatdan max nechta mening xabarim |
| `AIBOT_SCANCAP` | 0 (butun chat) | har chatda max nechta xabar ko'rib chiqiladi |
| `AIBOT_MAXCHATS` | 0 (cheksiz) | nechta chat |
| `AIBOT_CHATS` | — | aniq chat ID'lari (vergul bilan) |
| `--test` | — | sinov: 3 chat, 20 menikim, ≤2000 scan |

Misol (tezkor sinov, alohida bazaga):
```bash
AIBOT_DB=/tmp/test.db venv/bin/python build_persona.py --test
```

Embeddingni qayta-crawl'siz to'ldirish: `venv/bin/python embed.py`.

---

## 7. Fayllar

| Fayl | Vazifa |
|------|--------|
| `main.py` | asosiy bot (handlerlar, javob, buyruqlar) |
| `persona.py` | uslub korpusi + RAG izlash |
| `store.py` | holat/SQLite (block, vip, pauza, tarix, stats, eskalatsiya) |
| `media.py` | ovoz transkripsiya + rasm vision |
| `guardrails.py` | javob berilmaydigan mavzular (kalit so'z) |
| `config.py` | sozlamalar (.env'dan o'qiydi) |
| `build_persona.py` | tarixdan uslub korpusini yig'ish |
| `embed.py` | embeddingni to'ldirish |
| `login.py` | session yaratish |
| `facts.md` | bilim bazasi (siz yaratasiz) |
| `aibot.db` | barcha ma'lumot (korpus + holat) |
| `.env`, `session.txt` | maxfiy (repo'ga ketmaydi) |
| `aibot.service` | systemd unit |

---

## 8. Kuzatish va tashxis

```bash
journalctl -u aibot -f                    # jonli log
journalctl -u aibot -n 50 --no-pager      # oxirgi 50 qator
journalctl -u aibot --since "10 min ago"  # so'nggi 10 daqiqa
```

Logdagi belgilar: `💬` javob berildi · `🛡` guardrail · `🙋` handoff · `⏳` rate-limit.

---

## 9. Maxfiylik va xavfsizlik

- Bot **sizning accountingizdan** yozadi — har javob oxirida spoiler AI-belgi bor (oshkor).
- Persona faqat **siz yozgan** xabarlardan qurilgan (boshqalarniki emas, kontekstdan tashqari).
- AI javoblari korpusiga **qo'shilmaydi** (o'z-o'zini taqlib qilib buzilmasligi uchun).
- `.env` va `session.txt` — **hech kimga bermang**, bu accountingizga to'liq kirish.
- Guardrail pul/va'da/maxfiyni avtomatik to'sadi.

---

## 10. Xarajat

Har javob Claude **token** sarflaydi (pul). `/aistats` da kunlik/haftalik token ko'rinadi.
Tejash uchun: `AIBOT_MODEL=claude-haiku-4-5-20251001` (arzonroq) yoki `/aipause` kerakmas paytda.

---

## 11. Tez-tez muammolar

- **Bot javob bermayapti** → `/aipause off` qilingani, chat `/aion`, foydalanuvchi
  bloklanmaganini tekshiring; `journalctl -u aibot -f` ko'ring.
- **"ANTHROPIC_API_KEY yo'q"** → `.env`ga kalit yozing, `restart`.
- **Ovoz transkripsiya bo'lmayapti** → `faster-whisper` o'rnatilganini tekshiring;
  birinchi ovozli xabarda model yuklanadi (sekin bo'lishi mumkin).
- **Sozlama o'zgardi, ta'sir yo'q** → `sudo systemctl restart aibot`.
```
