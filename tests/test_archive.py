#!/usr/bin/env python3
"""archive.py sof funksiyalari uchun testlar (Telegram'siz).

Ishga tushirish:  venv/bin/python test_archive.py
"""

from aibot.infrastructure import dbsync
from aibot.infrastructure.schema import arc_edits, arc_msgs
from aibot.modules.archive.application import archive
from sqlalchemy import delete


def _purge_msg(msg_id: int) -> None:
    dbsync.execute(lambda _d: delete(arc_msgs).where(arc_msgs.c.msg_id == msg_id))


def _purge_edits(msg_id: int) -> None:
    dbsync.execute(lambda _d: delete(arc_edits).where(arc_edits.c.msg_id == msg_id))


MB = 1024 * 1024


class FakeMedia:
    def __init__(self, ttl_seconds=None, file_size=0):
        self.ttl_seconds = ttl_seconds
        self.file_size = file_size


class FakeMsg:
    """Pyrogram Message'ning kerakli qismini taqlid qiladi."""

    def __init__(self, **kw):
        for k in (
            "text",
            "caption",
            "photo",
            "video",
            "document",
            "audio",
            "voice",
            "video_note",
            "animation",
            "sticker",
            "from_user",
            "chat",
            "reply_to_message_id",
            "reply_to_message",
            "outgoing",
        ):
            setattr(self, k, kw.get(k))


def test_kind_of():
    assert archive.kind_of(FakeMsg(text="salom")) == "text"
    assert archive.kind_of(FakeMsg(photo=FakeMedia())) == "photo"
    assert archive.kind_of(FakeMsg(voice=FakeMedia())) == "voice"
    assert archive.kind_of(FakeMsg(document=FakeMedia())) == "document"
    # media caption bilan kelsa ham media deb tanilishi kerak (matn emas)
    assert archive.kind_of(FakeMsg(photo=FakeMedia(), caption="izoh")) == "photo"
    assert archive.kind_of(FakeMsg()) == "other"


def test_ttl_of():
    assert archive.ttl_of(FakeMsg(photo=FakeMedia(ttl_seconds=None))) == 0
    assert archive.ttl_of(FakeMsg(photo=FakeMedia(ttl_seconds=5))) == 1
    # view-once Telegram'da katta sentinel qiymat bilan keladi
    assert archive.ttl_of(FakeMsg(video=FakeMedia(ttl_seconds=2147483647))) == 1
    assert archive.ttl_of(FakeMsg(voice=FakeMedia(ttl_seconds=60))) == 1
    assert archive.ttl_of(FakeMsg(text="salom")) == 0
    # hujjatda ttl bo'lmaydi
    assert archive.ttl_of(FakeMsg(document=FakeMedia())) == 0


def test_size_of():
    assert archive.size_of(FakeMsg(video=FakeMedia(file_size=1234))) == 1234
    assert archive.size_of(FakeMsg(text="salom")) == 0
    # photo'da file_size bo'lmasligi mumkin
    assert archive.size_of(FakeMsg(photo=FakeMedia())) == 0


def test_plan_for():
    assert archive.plan_for("photo", 0, 2 * MB, 300) == "resend"
    assert archive.plan_for("video", 0, 500 * MB, 300) == "forward"
    # TTL bo'lsa hajmdan qat'i nazar resend (forward ishlamaydi)
    assert archive.plan_for("video", 1, 500 * MB, 300) == "resend"
    assert archive.plan_for("text", 0, 0, 300) == "resend"
    # chegaraning aynan o'zi resend bo'lib qolishi kerak
    assert archive.plan_for("video", 0, 300 * MB, 300) == "resend"


class FakeUser:
    def __init__(self, uid):
        self.id = uid


class FakeChat:
    def __init__(self, cid):
        self.id = cid


def test_should_archive_chat_boyicha():
    """Twin uchun suhbatning IKKALA tomoni bazaga tushadi — tekshiruv chat bo'yicha."""
    target = next(iter(archive.ARCHIVE_FROM)) if archive.ARCHIVE_FROM else 6512196296
    archive.ARCHIVE_FROM.add(target)

    m_hers = FakeMsg(text="salom", chat=FakeChat(target), from_user=FakeUser(target))
    assert archive.should_archive(m_hers) is True

    # o'z chiquvchi xabarimiz — chat baribir o'sha, demak bazaga tushadi
    m_mine = FakeMsg(text="javobim", chat=FakeChat(target), from_user=FakeUser(1396503733))
    assert archive.should_archive(m_mine) is True

    # boshqa suhbat — tegmaydi
    m_other = FakeMsg(text="begona", chat=FakeChat(555000111), from_user=FakeUser(555000111))
    assert archive.should_archive(m_other) is False

    assert archive.should_archive(FakeMsg(text="chatsiz", chat=None)) is False


def test_reply_va_from_id():
    """Dialog strukturasi: kim yozgan va nimaga javob bergan."""
    m = FakeMsg(text="javob", from_user=FakeUser(6512196296))
    m.reply_to_message_id = 614976
    assert archive.reply_to_of(m) == 614976
    assert archive.from_id_of(m) == 6512196296

    m2 = FakeMsg(text="oddiy", from_user=FakeUser(6512196296))
    m2.reply_to_message_id = None
    assert archive.reply_to_of(m2) is None

    m3 = FakeMsg(text="anonim", from_user=None)
    m3.reply_to_message_id = None
    assert archive.from_id_of(m3) == 0


def test_dialog_ikki_tomon_saqlanadi():
    """Twin dataseti: ikkala tomon + reply bog'lanishi bazada turishi kerak."""
    archive.init()
    for i in (999010, 999011):
        _purge_msg(i)

    archive.save_msg(999010, 42, 1700000000, "text", "u yozdi", 0, from_id=42)
    archive.save_msg(
        999011, 42, 1700000050, "text", "men javob berdim", 0, from_id=1396503733, reply_to=999010
    )

    a, b = archive.get_msg(999010), archive.get_msg(999011)
    assert a["from_id"] == 42
    assert a["reply_to"] is None
    assert b["from_id"] == 1396503733
    assert b["reply_to"] == 999010

    for i in (999010, 999011):
        _purge_msg(i)


def test_header_ttl_belgisi():
    h = archive.header("Dildora", 1700000000, ttl=1, body="salom")
    assert "🔥" in h
    assert "salom" in h
    assert "Dildora" in h
    h2 = archive.header("Dildora", 1700000000, ttl=0, body="salom")
    assert "🔥" not in h2


def test_header_stt():
    h = archive.header("Dildora", 1700000000, ttl=0, body="", stt="assalomu alaykum")
    assert "🎙" in h
    assert "assalomu alaykum" in h


def test_roundtrip_db():
    archive.init()
    _purge_msg(999001)
    _purge_edits(999001)

    archive.save_msg(999001, 42, 1700000000, "text", "salom", 0)
    row = archive.get_msg(999001)
    assert row["text"] == "salom"
    assert row["deleted_at"] is None

    archive.set_copy(999001, 555, "resend")
    assert archive.get_msg(999001)["grp_msg_id"] == 555
    assert archive.get_msg(999001)["method"] == "resend"

    archive.set_stt(999001, "matn")
    assert archive.get_msg(999001)["stt"] == "matn"

    r = archive.mark_deleted(999001, 1700000100)
    assert r is not None
    assert r["text"] == "salom"
    assert archive.get_msg(999001)["deleted_at"] == 1700000100

    archive.add_edit(999001, 1700000200, "eski matn")

    # noma'lum id — None qaytishi kerak (bizga tegishli bo'lmagan o'chirish)
    assert archive.mark_deleted(999999123, 1700000300) is None

    _purge_msg(999001)
    _purge_edits(999001)


def test_save_msg_takroriy_yozmaydi():
    archive.init()
    _purge_msg(999002)
    archive.save_msg(999002, 42, 1700000000, "text", "birinchi", 0)
    archive.save_msg(999002, 42, 1700000000, "text", "ikkinchi", 0)
    assert archive.get_msg(999002)["text"] == "birinchi"  # ustiga yozmaydi
    _purge_msg(999002)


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
