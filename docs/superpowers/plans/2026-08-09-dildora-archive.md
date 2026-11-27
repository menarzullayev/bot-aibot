# Dildora arxivi — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** @Perlsun (Dildora) yuborgan har bir xabarni maxfiy guruhga arxivlash va u xabarni o'chirsa/tahrirlasa buni guruhda belgilash.

**Architecture:** aibot ichida bitta yangi modul `archive.py` (mavjud `savemedia.py` o'rnini bosadi). Uch handler: yangi xabar, tahrir, o'chirish. Mazmun `aibot.db` dagi ikki jadvalga yoziladi (bu asosiy himoya), nusxa esa maxfiy superguruhga yuboriladi. Media **download → resend** yo'li bilan ko'chiriladi, chunki view-once/TTL media forward qilinmaydi.

**Tech Stack:** Python 3.12, kurigram (pyrogram 2.2.23), SQLite (`store.db()`), mavjud `kurigram-audio` Unix-socket STT servisi.

## Global Constraints

- Uzbek tilida izohlar va log matnlari — mavjud kod uslubiga mos.
- Log: `print(..., flush=True)` (systemd journal'ga tushadi).
- `VOICE_ONLY` rejimidan **mustaqil** ishlashi shart (aibot shu rejimda turibdi).
- `AIBOT_ARCHIVE_FROM` bo'sh bo'lsa modul butunlay o'chadi.
- Temp fayllar **`/data`** da (`/` diski 95% to'la, 20 GB bo'sh; `/data` da 17 GB).
- Yuklash muvaffaqiyatli bo'lgandagina temp fayl o'chiriladi.
- Katta fayl chegarasi: **300 MB**. TTL media hajmidan qat'i nazar har doim download.
- Test uslubi: `test_voicecmd.py` kabi sof-funksiya skripti, `venv/bin/python test_archive.py`. pytest yo'q.
- Sirlar `.env` da, kodda emas.

---

### Task 1: Maxfiy guruh va konfiguratsiya

**Files:**
- Modify: `/home/nsn/Telegram/aibot/.env`

**Interfaces:**
- Produces: `AIBOT_ARCHIVE_GROUP` — arxiv superguruhi id (manfiy `-100...` ko'rinishda)

- [ ] **Step 1: Superguruh yaratish**

`mcp__telegram-user__create_supergroup` bilan, `account=narzullayevs`:
title `📦 Dildora arxiv`, description `Avtomatik arxiv — o'chirilgan/tahrirlangan xabarlar`.
Qaytgan `id` ni yozib olish.

- [ ] **Step 2: Guruhga yozish mumkinligini tekshirish**

`mcp__telegram-user__send_message` bilan `account=narzullayevs`, `chat_id=<id>`,
matn `arxiv tayyor`. Muvaffaqiyatli bo'lsa — o'sha xabarni
`mcp__telegram-user__delete_messages` bilan o'chirish.

- [ ] **Step 3: `.env` ga sozlamalarni yozish**

```
# Dildora arxivi (archive.py)
AIBOT_ARCHIVE_FROM=6512196296
AIBOT_ARCHIVE_GROUP=<1-qadamdagi id>
AIBOT_ARCHIVE_TMP=/data/tmp/aibot-archive
AIBOT_ARCHIVE_MAXMB=300
AIBOT_ARCHIVE_STT=1
```

- [ ] **Step 4: Temp papkani yaratish**

Run: `mkdir -p /data/tmp/aibot-archive && df -h /data | tail -1`
Expected: papka yaratiladi, `/data` da kamida 15 GB bo'sh.

---

### Task 2: `archive.py` — baza qatlami va sof funksiyalar

**Files:**
- Create: `/home/nsn/Telegram/aibot/archive.py`
- Create: `/home/nsn/Telegram/aibot/test_archive.py`

**Interfaces:**
- Consumes: `store.db()` → `sqlite3.Connection`; `config` (env yuklash uchun)
- Produces:
  - `init() -> None` — jadvallarni yaratadi
  - `kind_of(message) -> str` — `text|photo|video|document|audio|voice|video_note|animation|other`
  - `ttl_of(message) -> int` — 1 = view-once/TTL, aks holda 0
  - `size_of(message) -> int` — bayt (noma'lum bo'lsa 0)
  - `plan_for(kind, ttl, size, max_mb) -> str` — `resend|forward|skip`
  - `save_msg(msg_id, chat_id, date, kind, text, ttl) -> None`
  - `set_copy(msg_id, grp_msg_id, method) -> None`
  - `set_stt(msg_id, stt) -> None`
  - `get_msg(msg_id) -> dict | None`
  - `mark_deleted(msg_id, ts) -> dict | None` — yozuvni qaytaradi
  - `add_edit(msg_id, ts, old_text) -> None`

- [ ] **Step 1: Yiqiladigan testni yozish**

`test_archive.py`:

```python
#!/usr/bin/env python3
"""archive.py sof funksiyalari uchun testlar (Telegram'siz).

Ishga tushirish:  venv/bin/python test_archive.py
"""

import archive


class FakeMedia:
    def __init__(self, ttl_seconds=None, file_size=0):
        self.ttl_seconds = ttl_seconds
        self.file_size = file_size


class FakeMsg:
    def __init__(self, **kw):
        for k in ("text", "caption", "photo", "video", "document", "audio",
                  "voice", "video_note", "animation"):
            setattr(self, k, kw.get(k))


def test_kind_of():
    assert archive.kind_of(FakeMsg(text="salom")) == "text"
    assert archive.kind_of(FakeMsg(photo=FakeMedia())) == "photo"
    assert archive.kind_of(FakeMsg(voice=FakeMedia())) == "voice"
    assert archive.kind_of(FakeMsg()) == "other"


def test_ttl_of():
    assert archive.ttl_of(FakeMsg(photo=FakeMedia(ttl_seconds=None))) == 0
    assert archive.ttl_of(FakeMsg(photo=FakeMedia(ttl_seconds=5))) == 1
    assert archive.ttl_of(FakeMsg(video=FakeMedia(ttl_seconds=2147483647))) == 1
    assert archive.ttl_of(FakeMsg(text="salom")) == 0


def test_size_of():
    assert archive.size_of(FakeMsg(video=FakeMedia(file_size=1234))) == 1234
    assert archive.size_of(FakeMsg(text="salom")) == 0


def test_plan_for():
    MB = 1024 * 1024
    # oddiy kichik media -> download+resend
    assert archive.plan_for("photo", 0, 2 * MB, 300) == "resend"
    # katta, TTL emas -> forward
    assert archive.plan_for("video", 0, 500 * MB, 300) == "forward"
    # TTL bo'lsa hajmdan qat'i nazar -> resend
    assert archive.plan_for("video", 1, 500 * MB, 300) == "resend"
    # matn media emas
    assert archive.plan_for("text", 0, 0, 300) == "resend"


def test_roundtrip_db():
    archive.init()
    archive.save_msg(999001, 42, 1700000000, "text", "salom", 0)
    row = archive.get_msg(999001)
    assert row["text"] == "salom"
    assert row["deleted_at"] is None
    archive.set_copy(999001, 555, "resend")
    assert archive.get_msg(999001)["grp_msg_id"] == 555
    r = archive.mark_deleted(999001, 1700000100)
    assert r["text"] == "salom"
    assert archive.get_msg(999001)["deleted_at"] == 1700000100
    archive.add_edit(999001, 1700000200, "eski matn")
    assert archive.get_msg(999001) is not None
    archive.db_exec("DELETE FROM arc_msgs WHERE msg_id=999001")
    archive.db_exec("DELETE FROM arc_edits WHERE msg_id=999001")


if __name__ == "__main__":
    passed = failed = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        try:
            fn()
            print(f"  ok  {name}")
            passed += 1
        except AssertionError as e:
            print(f"FAIL  {name}: {e}")
            failed += 1
    print(f"\n{passed} o'tdi, {failed} yiqildi")
    raise SystemExit(1 if failed else 0)
```

- [ ] **Step 2: Testni ishga tushirib yiqilishini ko'rish**

Run: `venv/bin/python test_archive.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'archive'`

- [ ] **Step 3: `archive.py` ning baza qatlamini yozish**

Modul boshi: env sozlamalar (`ARCHIVE_FROM`, `GROUP_ID`, `TMP_DIR`, `MAX_MB`, `USE_STT`),
`MEDIA_KINDS` ro'yxati, `init()` quyidagi sxema bilan:

```sql
CREATE TABLE IF NOT EXISTS arc_msgs(
  msg_id     INTEGER PRIMARY KEY,
  chat_id    INTEGER NOT NULL,
  date       INTEGER NOT NULL,
  kind       TEXT NOT NULL,
  text       TEXT DEFAULT '',
  ttl        INTEGER DEFAULT 0,
  grp_msg_id INTEGER,
  method     TEXT,
  stt        TEXT DEFAULT '',
  deleted_at INTEGER
);
CREATE TABLE IF NOT EXISTS arc_edits(
  msg_id INTEGER NOT NULL, ts INTEGER NOT NULL, old_text TEXT
);
CREATE INDEX IF NOT EXISTS arc_edits_msg ON arc_edits(msg_id);
```

`kind_of` — `MEDIA_KINDS` bo'yicha birinchi mavjud atribut, matn bo'lsa `text`, aks holda `other`.
`ttl_of` — media obyektining `ttl_seconds` qiymati truthy bo'lsa 1.
`size_of` — media obyektining `file_size` (photo'da bo'lmasligi mumkin → 0).
`plan_for` — `ttl` bo'lsa `resend`; kind media va `size > max_mb*1024*1024` bo'lsa `forward`; aks holda `resend`.
`db_exec(sql, args=())` — yordamchi.

- [ ] **Step 4: Testni qayta ishga tushirish**

Run: `venv/bin/python test_archive.py`
Expected: PASS — `5 o'tdi, 0 yiqildi`

---

### Task 3: Ko'chirish qatlami (download → resend / forward)

**Files:**
- Modify: `/home/nsn/Telegram/aibot/archive.py`

**Interfaces:**
- Consumes: Task 2 dagi `plan_for`, `kind_of`, `ttl_of`, `size_of`
- Produces:
  - `async def copy_to_group(client, message, kind, ttl, method) -> int | None` — guruhdagi nusxa id
  - `def header(message, ttl, stt="") -> str` — sarlavha matni

- [ ] **Step 1: `header()` ni yozish**

Ko'rinish: `👤 Dildora · 09.08 21:40` + TTL bo'lsa ` · 🔥 bir martalik` + STT bo'lsa yangi qatorda `🎙 <matn>` + asl caption/matn.

- [ ] **Step 2: `copy_to_group()` ni yozish**

- `method == "forward"` → `message.forward(GROUP_ID)`, qaytgan xabar id.
- `method == "resend"` va `kind == "text"` → `client.send_message(GROUP_ID, header)`.
- `method == "resend"` va media → `client.download_media(message, file_name=<TMP_DIR>/<msg_id>_<fayl nomi>)`,
  so'ng kind bo'yicha `send_photo/send_video/send_document/send_audio/send_voice/send_video_note/send_animation`
  (`caption=header`, `video_note` va `voice` uchun caption yo'q → oldindan alohida matn yuboriladi),
  so'ng `finally` blokida temp fayl **faqat yuborish muvaffaqiyatli bo'lsa** o'chiriladi.
- Har qanday xatoda `print` bilan log va `None` qaytarish.

- [ ] **Step 3: FloodWait himoyasini qo'shish**

`savemedia.py` dagi mantiq: `FloodWait` da `e.value + 1` soniya kutish, 3 martagacha urinish.

- [ ] **Step 4: Sintaksis tekshiruvi**

Run: `venv/bin/python -c "import py_compile; py_compile.compile('archive.py', doraise=True); print('OK')"`
Expected: `OK`

---

### Task 4: Uch handler + STT

**Files:**
- Modify: `/home/nsn/Telegram/aibot/archive.py`

**Interfaces:**
- Consumes: Task 3 dagi `copy_to_group`, `header`; `voicecmd._post` (STT uchun)
- Produces: `register(app) -> bool`, `async def catchup(app) -> None`

- [ ] **Step 1: Yangi xabar handleri**

```
_on_message(client, message):
    kind = kind_of(m); ttl = ttl_of(m); size = size_of(m)
    text = m.text or m.caption or ""
    save_msg(...)                      # AVVAL bazaga — asosiy himoya
    stt = await _try_stt(client, m) if kind == "voice" and USE_STT else ""
    if stt: set_stt(...)
    gid = await copy_to_group(client, m, kind, ttl, plan_for(...))
    if gid: set_copy(m.id, gid, method)
```

- [ ] **Step 2: `_try_stt()` — ovozni matnga o'girish**

Ovoz faylini temp'ga yuklab, `voicecmd._post("/stt/aisha", {"path": path})` chaqiriladi.
Xato bo'lsa bo'sh satr qaytadi (arxivlash to'xtamaydi). Temp fayl doim o'chiriladi.

- [ ] **Step 3: Tahrir handleri**

```
_on_edit(client, message):
    old = get_msg(message.id)
    new_text = message.text or message.caption or ""
    if not old or old["text"] == new_text: return
    add_edit(message.id, now, old["text"])
    client.send_message(GROUP_ID, f"✏️ tahrirladi\nOldin: {old['text']}\nHozir: {new_text}",
                        reply_to_message_id=old["grp_msg_id"])
    db_exec("UPDATE arc_msgs SET text=? WHERE msg_id=?", (new_text, message.id))
```

- [ ] **Step 4: O'chirish handleri**

```
_on_delete(client, messages):
    for m in messages:
        row = mark_deleted(m.id, now)
        if not row: continue          # bizga tegishli emas — jim
        client.send_message(GROUP_ID, f"🗑 o'chirdi {HH:MM}",
                            reply_to_message_id=row["grp_msg_id"])
```

**Muhim:** `DeletedMessagesHandler` shaxsiy chat uchun `chat` bermaydi — faqat `id`.
Shuning uchun `mark_deleted` yagona kalit `msg_id` bo'yicha qidiradi. Bu ishlaydi,
chunki user akkauntida shaxsiy chat xabarlari yagona ketma-ketlikdan raqam oladi
(2026-08-08 da tasdiqlangan: DM `614562` → Saved Messages nusxasi `614563`).

- [ ] **Step 5: `register()` — uch handlerni ro'yxatga olish**

```python
app.add_handler(MessageHandler(_on_message, base_filter), group=3)
app.add_handler(EditedMessageHandler(_on_edit, base_filter), group=3)
app.add_handler(DeletedMessagesHandler(_on_delete), group=3)
```
`base_filter = filters.private & filters.incoming & filters.user(list(ARCHIVE_FROM)) & ~filters.service`
(media filtri YO'Q — endi matn ham kerak).

- [ ] **Step 6: `catchup()` ni ko'chirish**

`savemedia.catchup()` mantiqini olib kelish, lekin media emas — **hamma** xabar uchun,
va `_deliver` o'rniga yangi ko'chirish qatlamidan foydalanadi. Birinchi ishga
tushishda faqat boshlang'ich chiziq qo'yiladi (eski tarix to'kilmaydi).

- [ ] **Step 7: Sintaksis + test**

Run: `venv/bin/python test_archive.py && venv/bin/python -c "import archive; print('import OK')"`
Expected: testlar o'tadi, import OK

---

### Task 5: main.py ga ulash, savemedia'ni olib tashlash

**Files:**
- Modify: `/home/nsn/Telegram/aibot/main.py` (import qatori va `main()` ichidagi blok)
- Delete: `/home/nsn/Telegram/aibot/savemedia.py`, `savemedia_state.json`

- [ ] **Step 1: Importni almashtirish**

`import savemedia` → `import archive` (alifbo tartibi: persona, archive... — aslida
`archive` `config` dan oldin keladi, shuning uchun import bloki boshiga qo'yiladi).

- [ ] **Step 2: `main()` dagi blokni almashtirish**

```python
    if archive.register(app):
        _BG.append(asyncio.create_task(archive.catchup(app)))
        print(f"📦 arxiv yoqildi: {sorted(archive.ARCHIVE_FROM)} → {archive.GROUP_ID}", flush=True)
```

- [ ] **Step 3: savemedia fayllarini o'chirish**

`savemedia.py` va `savemedia_state.json` o'chiriladi (vazifasi to'liq `archive.py` ga o'tdi).
`main.py.bak-savemedia-20260808` zaxirasi qoladi.

- [ ] **Step 4: Servisni qayta ishga tushirish**

Run: `sudo systemctl restart aibot && sleep 12 && journalctl -u aibot -n 20 --no-pager | grep -E "arxiv|✅|Traceback"`
Expected: `📦 arxiv yoqildi: [6512196296] → -100...` va `✅ aibot FAQAT-OVOZ rejimida`, Traceback yo'q

---

### Task 6: Jonli test va tozalash

**Files:** yo'q (faqat tekshiruv)

Barcha testlar @menarzullayev (`saidakbar`) → @NarzullayevS yo'nalishida, ya'ni
vaqtincha `AIBOT_ARCHIVE_FROM=6512196296,1808327630`, test oxirida qaytariladi.

- [ ] **Step 1: Test rejimini yoqish**

`.env` da `AIBOT_ARCHIVE_FROM` ga `,1808327630` qo'shish, servisni restart qilish.

- [ ] **Step 2: Matn testi**

`send_message` bilan `salom test-1` yuborish → guruhda paydo bo'lishini tekshirish.

- [ ] **Step 3: Oddiy rasm testi**

`send_photo` → guruhda rasm + sarlavha.

- [ ] **Step 4: View-once rasm testi (ASOSIY)**

`mcp__telegram-user__send_photo` da `has_spoiler` emas, balki **view-once** kerak.
Agar MCP view-once'ni qo'llab-quvvatlamasa — bu qadam qo'lda tekshiriladi va
natija hisobotda ochiq aytiladi. Guruhda `🔥 bir martalik` belgisi kutiladi.

- [ ] **Step 5: Tahrir testi**

`edit_message` bilan `salom test-1` → `salom test-1 (tahrirlangan)` →
guruhda `✏️ tahrirladi / Oldin: ... / Hozir: ...`.

- [ ] **Step 6: O'chirish testi**

`delete_messages` bilan test xabarlarni o'chirish → guruhda `🗑 o'chirdi HH:MM`.

- [ ] **Step 7: Disk va temp tekshiruvi**

Run: `ls -la /data/tmp/aibot-archive; df -h /data | tail -1`
Expected: papka **bo'sh**, `/data` da joy kamaymagan.

- [ ] **Step 8: Tozalash**

`.env` dagi test id olib tashlanadi, guruhdagi barcha test yozuvlari o'chiriladi,
`arc_msgs`/`arc_edits` dan test qatorlari o'chiriladi, servis restart qilinadi.

- [ ] **Step 9: Yakuniy holat tekshiruvi**

Run: `journalctl -u aibot --since "1 min ago" | grep -E "arxiv|Traceback"`
Expected: `📦 arxiv yoqildi: [6512196296] → -100...`, Traceback yo'q.

---

## Self-Review

**Spec coverage:** matn+media arxivlash (Task 3,4) · download+resend (Task 3) ·
katta fayl→forward (Task 2 `plan_for`, Task 3) · TTL har doim resend (Task 2) ·
tahrir (Task 4) · o'chirish (Task 4) · STT (Task 4) · maxfiy guruh (Task 1) ·
temp `/data` + o'chirish (Task 1,3) · catchup saqlanadi (Task 4) · test rejasi (Task 6).
Qamrab olinmagan spec bandi topilmadi.

**Ma'lum xavf:** MCP `send_photo` view-once yubora olmasligi mumkin (Task 6 Step 4) —
u holda bu holat avtomatik tasdiqlanmaydi va hisobotda ochiq aytiladi.
