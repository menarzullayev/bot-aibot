# aibot ovoz buyruqlari — `.tts` va `.stt`

Sana: 2026-07-27 · Holat: tasdiqlangan

## Maqsad

@NarzullayevS akkauntida istalgan chatda xabarga `.tts` deb reply qilib matnni
ovozga, `.stt` deb reply qilib ovozni matnga o'girish.

## Nega aibot ichida

`kurigram-mcp` Telegram'ni tinglamaydi — u MCP so'rov-javob serveri, unda hech
qanday `on_message` handler yo'q. `aibot.service` esa @NarzullayevS da jonli va
`filters.outgoing` orqali owner'ning har bir xabarini allaqachon ko'radi
(`main.py` handler ro'yxatga olish, group=1). Shu sababli buyruqlar aibot ichiga
qo'shiladi; yangi Telegram sessiya ochilmaydi (ban xavfi — @NarzullayevS shaxsiy
akkaunt).

## Arxitektura

Yangi modul **`voicecmd.py`**. Tashqi interfeysi ikkita nom:

```python
PREFIXES = (".tts", ".stt")
async def dispatch(client, message) -> bool     # True = buyruq bajarildi
```

`main.py` da ovoz buyruqlari uchun **alohida handler** ro'yxatga olinadi:

```python
async def _own_msg_filter(_, __, m):
    return voicecmd.is_own_message(m)

app.add_handler(
    MessageHandler(
        voice_handle,
        filters.create(_own_msg_filter) & filters.text & ~filters.service,
    ),
    group=2,
)
```

**`filters.outgoing` ishlatib BO'LMAYDI.** Dastlabki urinishda hook `owner_handle`
ichiga (u `filters.outgoing` ga bog'langan) qo'yilgan edi va Saved Messages'da
umuman ishlamadi. Sabab Pyrogram'ning o'z hujjatida yozilgan:

> `outgoing` — *"Messages sent to your own chat (Saved Messages) are **not**
> recognized as outgoing."*

Ya'ni Saved Messages'ga yozilgan xabarда `outgoing=False` (API javobida
tasdiqlangan) va u `incoming` deb hisoblanadi. Buyruq aynan eng ko'p
sinaladigan joyda ishga tushmasdi. `from_user.is_self` esa ikkala holatda ham
to'g'ri — `voicecmd.is_own_message()` shunga tayanadi.

`owner_handle` da faqat chetlab o'tish qoladi (dispatch emas), aks holda oddiy
chatda `.tts` yozish "owner qo'lda yozdi" deb hisoblanib, bot o'sha chatda
`TAKEOVER_MIN` (10) daqiqaga jim bo'lib qolardi:

```python
if txt.lower().startswith(voicecmd.PREFIXES):
    return
```

`handle` (group=0) ga guard kerak emas: u allaqachon `u.id == MY_ID` da
qaytadi, ya'ni Saved Messages'ni umuman qayta ishlamaydi.

## Faqat-ovoz rejimi

`AIBOT_VOICE_ONLY=1` bo'lsa persona avto-javob (`handle`), takeover va owner
buyruqlari (`owner_handle`) **umuman ro'yxatga olinmaydi**, `persona.init()` va
haftalik xulosa ham o'tkazib yuboriladi; `ANTHROPIC_API_KEY` talab qilinmaydi.
Faqat `.tts`/`.stt` ishlaydi.

Bu rejim shaxsiy asosiy akkaunt uchun: u yerda bot begonalarga o'zi javob
berib yuborishi kerak emas.

`main.py` audio haqida hech narsa bilmaydi; `voicecmd.py` persona/RAG haqida
hech narsa bilmaydi. Modul ichida to'rt bo'lak: socket klienti, kirill→lotin
translit, `_cmd_tts`, `_cmd_stt`.

## Buyruq grammatikasi

| Buyruq | Natija |
|---|---|
| `.tts` | reply matni, `sardor` ovozi |
| `.tts madina` | reply matni, `madina` ovozi |
| `.tts salom qalaysiz` | shu matn, `sardor` |
| `.tts madina salom` | shu matn, `madina` |
| `.stt` | reply'dagi ovozli xabar → matn |

Birinchi so'z `sardor`/`madina`/`male`/`female` bo'lsa ovoz nomi deb olinadi,
aks holda matnning bir qismi. Azure boshqa ovozni qabul qilmaydi
(`audio_service/azure_engine.py:32`).

**Matn manbai — aniq qoida:** ovoz nomi ajratilgandan keyin qolgan matn bo'sh
bo'lmasa, o'sha ishlatiladi; bo'sh bo'lsa reply'ning matni/caption'i olinadi.

Prefiks **aniq** taqqoslanadi (birinchi so'z `.tts` yoki `.stt` bo'lishi kerak),
shuning uchun `.ttsfoo` kabi so'zlar buyruq deb qabul qilinmaydi.

## Ma'lumot oqimi

**`.tts`** — matnni ol → kirill bo'lsa lotinga o'gir → sintez (pastda) →
javobdagi `path` → `send_voice(...)` reply sifatida → buyruq xabarini o'chir →
vaqtinchalik faylni o'chir.

**Sintez va zaxira dvigatel.** Avval `POST /tts/azure {text, voice,
format:"ogg"}`. Azure xato qaytarsa — `POST /tts/mms` (Meta MMS, lokal va
bepul). Bu nazariy ehtiyot chorasi emas: ishlab chiqish paytida Azure **401**
qaytardi, ya'ni `azure.json` dagi kalit (region `eastus`) muddati o'tgan.
Fallback tufayli `.tts` bugun ham ishlaydi.

MMS ovoz nomlari boshqacha va **noma'lum nomni jimgina erkak ovoziga**
aylantiradi (`mms_worker.py:34`), shuning uchun aniq moslashtiriladi:
`sardor|male → male`, `madina|female → female`. Busiz `.tts madina` erkak
ovozida chiqib ketardi.

**`.stt`** — reply'dagi voice/audio/video_note ni tempfile'ga yuklab ol →
`POST /stt/aisha {path}` → javobdagi `text` → o'sha ovozli xabarga reply →
buyruq xabarini o'chir.

Kirill→lotin translit shart: Azure va MMS o'zbek ovozlari lotin yozuvini kutadi,
kirill matnni noto'g'ri o'qiydi.

## Socket yo'li (integratsiya xavfi)

`aibot.service` — **tizim** servisi, muhitida faqat `HOME=/home/nsn` bor,
`XDG_RUNTIME_DIR` **yo'q**. kurigram-mcp'ning `audio_client.py` si socket yo'lini
`$XDG_RUNTIME_DIR` dan quradi, ya'ni aibot ichida `/tmp/kurigram-audio.sock` ga
tushib qolardi va hech qachon ishlamasdi.

Shu sababli o'sha modul import qilinmaydi — `config.py` da yo'l UID'dan
hisoblanadi:

```python
AUDIO_SOCK = os.getenv(
    "KURIGRAM_AUDIO_SOCK", f"/run/user/{os.getuid()}/kurigram-audio.sock"
)
```

`kurigram-audio.service` — foydalanuvchi servisi, `active + enabled`, va
foydalanuvchida `Linger=yes`, shuning uchun `/run/user/1000` reboot'dan keyin
ham, tizimga kirmagan holda ham mavjud bo'ladi.

kurigram-mcp'dan kod import qilinmaydi (boshqa loyiha, boshqa venv) — protokol
ikkita POST so'rovi, `voicecmd.py` ichida ~25 qatorlik o'z klienti yoziladi.

## Xatoliklar

Hech qanday xato aibot'ni yiqitmaydi. `dispatch` prefiks mos kelgan zahoti
**doim `True`** qaytaradi (xato bo'lsa ham) — shunda takeover yoqilmaydi.

| Holat | Javob |
|---|---|
| socket topilmadi | `⚠️ audio servis ishlamayapti` |
| `.stt` reply'siz yoki ovozsiz | `⚠️ ovozli xabarga reply qiling` |
| `.tts` uchun matn yo'q | `⚠️ matn yo'q` |
| matn > 1500 belgi | `⚠️ matn juda uzun` |
| transkript bo'sh | `⚠️ nutq aniqlanmadi` |
| gateway 4xx/5xx | `⚠️ xato: <qisqa sabab>` |

Xatoda buyruq xabari **o'chirilmaydi** — nima yozilgani ko'rinib tursin.
Transkript 3800 belgidan uzun bo'lsa qirqiladi (Telegram chegarasi 4096).

HTTP `httpx.AsyncClient(transport=AsyncHTTPTransport(uds=...))` orqali, ya'ni
STT'ning bir necha soniyasi davomida event-loop bloklanmaydi va bot boshqa
suhbatlarga javob berishda davom etadi.

## Test

- Sof funksiyalar (`to_latin`, `parse`) — Telegram'siz unit-testlar.
- Socket klienti — jonli smoke-test: haqiqiy `/tts/azure` va `/stt/aisha`.
- Yakuniy — Saved Messages'da `.tts salom` va o'z ovozli xabaringizga `.stt`.

## Qamrovdan tashqarida

Ovoz tezligi/ohangi argumentlari, `uzbek_tts` klon ovozi, `gigaam` dvigateli,
kiruvchi (begona) xabarlardan buyruq qabul qilish.
