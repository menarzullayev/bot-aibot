# Dildora arxivi — o'chirilgan/tahrirlangan xabarlarni saqlash

Sana: 2026-08-09 · Holat: dizayn tasdiqlangan, implementatsiya kutilmoqda

## Muammo

@Perlsun (Dildora, `6512196296`) kun davomida xabar yozadi; javob kechikkanda
xabarni o'chirib yuborishi mumkin. O'chirilgan xabar mazmuni yo'qoladi.

Telegram o'chirish yangilanishida faqat xabar **ID**'sini yuboradi, mazmunini
emas. Demak mazmun **oldindan** saqlangan bo'lishi shart — "hamma xabarni
qayd qilish" tanlov emas, majburiy shart.

## Tasdiqlangan qarorlar

| Savol | Qaror |
|---|---|
| Natija | Hamma xabar nusxalanadi **va** o'chirilgani alohida belgilanadi |
| Joy | Yangi **maxfiy superguruh** (faqat egasi a'zo, mute) |
| Media ko'chirish | **Download → resend** (forward EMAS) — view-once/TTL forward qilinmaydi |
| Katta fayl (>300 MB) | Download o'rniga **forward** (disk/vaqt tejash) |
| View-once / TTL | **Arxivlanadi**, guruhda `🔥 bir martalik` deb belgilanadi |
| Tahrirlangan xabar | Eski matn ham saqlanadi |
| Ovozli xabar | Mavjud STT bilan matnga o'giriladi |
| Bildirishnoma | Guruh mute; alohida ovozli signal so'ralmadi |

## Arxitektura

`savemedia.py` → **`archive.py`** ga o'sadi. Saved Messages'ga yuborish
to'xtaydi — hammasi arxiv guruhiga boradi. aibot ichida `group=3`,
`VOICE_ONLY` rejimidan mustaqil, `AIBOT_ARCHIVE_FROM` bo'sh bo'lsa o'chadi.

Uchta handler:

- `MessageHandler` — Perlsun DM'dagi **hamma** xabar (matn + media)
- `EditedMessageHandler` — tahrir
- `DeletedMessagesHandler` — o'chirish

## Ma'lumot modeli (aibot.db)

```sql
CREATE TABLE arc_msgs(
  msg_id     INTEGER PRIMARY KEY,  -- akkaunt bo'yicha yagona (quyida izoh)
  chat_id    INTEGER NOT NULL,
  date       INTEGER NOT NULL,
  kind       TEXT NOT NULL,        -- text|photo|video|document|audio|voice|video_note|animation
  text       TEXT DEFAULT '',      -- matn yoki caption
  ttl        INTEGER DEFAULT 0,    -- 1 = view-once/TTL
  grp_msg_id INTEGER,              -- arxiv guruhidagi nusxa
  method     TEXT,                 -- resend|forward|skipped
  stt        TEXT DEFAULT '',      -- ovoz transkripsiyasi
  deleted_at INTEGER               -- NULL bo'lmasa — o'chirilgan
);
CREATE TABLE arc_edits(
  msg_id INTEGER, ts INTEGER, old_text TEXT
);
```

**Nega `msg_id` yakka kalit bo'la oladi:** user akkauntlarida shaxsiy chat
xabarlari yagona ketma-ketlikdan raqam oladi. 2026-08-08 testida bu
tasdiqlandi — DM xabari `614562`, uning Saved Messages'dagi nusxasi `614563`.
Bu muhim, chunki Pyrogram o'chirish yangilanishida shaxsiy chat uchun `chat`
maydonini bermaydi — faqat ID qoladi va biz uni shu jadvaldan topamiz.

## Oqim

**Yangi xabar:**
1. `arc_msgs` ga yoziladi (mazmun bilan — bu asosiy himoya).
2. Guruhga ko'chiriladi:
   - matn → oddiy xabar
   - media ≤300 MB yoki TTL → `/data/tmp/aibot-archive` ga download → guruhga
     resend → **temp fayl darhol o'chiriladi**
   - media >300 MB va TTL emas → forward
   - TTL media **hajmidan qat'i nazar** har doim download (forward ishlamaydi)
   - ovoz → resend + STT matni sarlavhada
3. Guruhdagi nusxa id'si `grp_msg_id` ga yoziladi.

Sarlavha: kim, sana-vaqt, TTL bo'lsa `🔥 bir martalik`.

**Tahrir:** eski matn `arc_edits` ga → guruhga `✏️ oldin: ...` (nusxaga reply).

**O'chirish:** `msg_id` bo'yicha topiladi → `deleted_at` yoziladi → guruhdagi
nusxaga reply: `🗑 o'chirdi HH:MM`. Topilmasa — jimgina o'tkazib yuboriladi
(bizga tegishli bo'lmagan o'chirish).

## Xatolar va chegaralar

- Yuklash muvaffaqiyatli bo'lsagina temp fayl o'chadi; aks holda fayl qoladi va
  keyingi ishga tushishda qayta urinib ko'riladi.
- `/` diski 95% to'la (20 GB bo'sh) — shu sababli temp `/data` da (17 GB bo'sh).
- FloodWait — kutib qayta urinish (savemedia'dagi mantiq qayta ishlatiladi).
- Startda arxiv guruhi mavjudligi tekshiriladi; yo'q bo'lsa log'ga xato.
- Bugungi `catchup()` (o'chiq turgan paytdagi media) saqlanadi.

**Yengib bo'lmaydigan chegara:** aibot xabar **kelgan** paytda oflayn bo'lsa,
o'sha xabar umuman qayd etilmaydi. Aksincha, o'chirish paytida oflayn bo'lsa —
mazmun bazada qoladi, faqat "o'chirildi" belgisi qo'yilmaydi.

## Test rejasi

@menarzullayev → @NarzullayevS orqali (bugungi tasdiqlangan usul):
1. Oddiy rasm → guruhda paydo bo'lishi
2. **View-once rasm** → guruhda `🔥` belgisi bilan paydo bo'lishi (asosiy holat)
3. Matn → guruhda paydo bo'lishi
4. Matnni tahrirlash → `✏️ oldin: ...`
5. O'chirish → `🗑 o'chirdi HH:MM`
6. Temp papka bo'sh qolgani va disk o'smagani

Testdan keyin barcha test xabarlari va guruh yozuvlari tozalanadi.

## Konfiguratsiya

```
AIBOT_ARCHIVE_FROM=6512196296     # bo'sh => modul o'chiq
AIBOT_ARCHIVE_GROUP=<guruh id>
AIBOT_ARCHIVE_TMP=/data/tmp/aibot-archive
AIBOT_ARCHIVE_MAXMB=300
AIBOT_ARCHIVE_STT=1
```

## Implementatsiya izohlari (2026-08-09, jonli test)

Qurish paytida ikkita bag topildi va tuzatildi — ikkalasi ham dizaynda ko'rinmagan:

1. **`_on_delete` filtrsiz ishlaydi.** O'chirish yangilanishi filtr qabul
   qilmaydi, ya'ni handler HAMMA chatdagi o'chirishni eshitadi. Arxiv guruhidan
   xabar o'chirilsa, uning id'si tasodifan shaxsiy chat id'siga to'g'ri kelib
   soxta "🗑" qo'yishi mumkin edi. Yechim: Pyrogram shaxsiy chatda `chat=None`
   beradi, kanal/superguruhda esa to'ldiradi — shuning uchun `chat is not None`
   bo'lganlari o'tkazib yuboriladi. Jonli tekshirildi: 10 ta guruh xabari
   o'chirilganda 0 ta soxta belgi.

2. **`catchup()` o'z xabarlarimizni ham arxivlagan.** `get_chat_history()`
   chatdagi hamma xabarni beradi; jonli handlerdagi `filters.incoming` u yerda
   qo'llanmaydi. Yechim: `should_archive()` sof funksiyasi (regressiya testi
   bilan qoplangan).

Jonli test natijasi: matn ✅ · oddiy rasm ✅ · **view-once rasm 🔥 ✅** · ovoz+STT ✅ ·
tahrir ✏️ ✅ · o'chirish 🗑 ✅ · catchup ✅ · temp papka bo'sh, disk o'zgarmagan ✅.
STT quvuri ishlaydi, lekin sifat sintetik TTS ovozida past bo'ldi — tirik odam
ovozida yaxshiroq kutiladi (alohida tekshirilmagan).

## Kengaytma: twin uchun dialog dataseti (2026-08-09)

Arxivning asl vazifasi — o'chirilgan xabarni saqlash. Keyinchalik baza
"twin" (dialog modeli) uchun ham ishlatilishi kerakligi ma'lum bo'ldi, va
bunga uchta narsa yetishmasdi: **egasining o'z xabarlari**, **reply
bog'lanishi** va **eski tarix**.

Qo'shildi:

- `arc_msgs` ga `from_id` va `reply_to` ustunlari (oddiy `ADD COLUMN`).
- Handler filtri `filters.incoming & filters.user(...)` dan
  `filters.chat(...)` ga o'zgardi — suhbatning ikkala tomoni bazaga tushadi.
  Guruhga ko'chirish esa `_on_message` ichida `outgoing` bo'yicha ajratiladi:
  **egasining xabarlari faqat bazaga, guruhga emas** (guruh "Dildora nima
  yozdi va nimani o'chirdi" oynasi bo'lib qolishi uchun).
- `backfill()` — bir martalik eski tarixni bazaga to'ldiradi
  (`AIBOT_ARCHIVE_BACKFILL=all`, tugagach qatorni olib tashlash kerak).
  Faqat bazaga yozadi, guruhga tegmaydi, STT ishlatmaydi, har 50 xabarda
  1 soniya kutadi.
- `fill_meta()` — `save_msg` ataylab `INSERT OR IGNORE` bo'lgani uchun,
  ustunlar qo'shilishidan oldin yozilgan qatorlar bo'sh `from_id` bilan
  qolgandi; backfill ularni `grp_msg_id` ga tegmasdan to'ldiradi.

Natija (143 yozuv): Dildora 72 · egasi 71 · atribusiyasiz **0** ·
reply bog'lanishi 107 · guruh nusxasiga bog'langan 31.

Filtr simlari alohida tekshirildi (Dildora'dan kiruvchi ✅ · egasidan
chiquvchi ✅ · boshqa suhbat ❌ · guruh ❌).

## Maxfiylik izohi

Arxiv butunlay lokal va shaxsiy (faqat egasi a'zo bo'lgan guruh + lokal SQLite).
View-once media yuboruvchining "saqlama" signalini olib yuradi; egasi buni
bilgan holda arxivlashni tanladi.
