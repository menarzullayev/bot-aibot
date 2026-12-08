#!/usr/bin/env python3
"""voicecmd sof funksiyalari uchun testlar (Telegram'siz).

Ishga tushirish:  venv/bin/python test_voicecmd.py
"""

from aibot import config
from aibot.modules.voice.application import voicecmd
from aibot.modules.voice.application.voicecmd import parse, to_latin

V = config.TTS_VOICE  # default ovoz


def test_parse_tts():
    assert parse(".tts") == ("tts", V, "")
    assert parse(".tts madina") == ("tts", "madina", "")
    assert parse(".tts salom qalaysiz") == ("tts", V, "salom qalaysiz")
    assert parse(".tts madina salom") == ("tts", "madina", "salom")
    assert parse(".tts male salom") == ("tts", "male", "salom")


def test_parse_case_insensitive():
    assert parse(".TTS Salom") == ("tts", V, "Salom")  # matn holati saqlanadi
    assert parse(".tts MADINA salom") == ("tts", "madina", "salom")


def test_parse_stt():
    assert parse(".stt")[0] == "stt"
    assert parse("  .stt  ")[0] == "stt"


def test_parse_rejects_non_commands():
    for bad in (".ttsfoo", "salom", "", "tts", "..tts", "a .tts"):
        assert parse(bad) == ("", "", ""), bad


def test_to_latin_passthrough():
    assert to_latin("salom") == "salom"
    assert to_latin("Hello, world 123!") == "Hello, world 123!"


def test_to_latin_cyrillic():
    assert to_latin("салом дунё") == "salom dunyo"
    assert to_latin("Салом") == "Salom"
    assert to_latin("ЎЗБЕКИСТОН") == "OʻZBEKISTON"
    assert to_latin("ғalati") == "gʻalati"
    assert to_latin("ҳамма қалай") == "hamma qalay"
    assert to_latin("цирк") == "tsirk"


def test_to_latin_mixed():
    assert to_latin("Salom, ҳамма!") == "Salom, hamma!"


def test_prefixes_exact():
    assert voicecmd.PREFIXES == (".tts", ".stt")


class _FakeUser:
    def __init__(self, is_self):
        self.is_self = is_self


class _FakeMsg:
    def __init__(self, is_self=True, outgoing=False):
        self.text = ".tts salom"
        self.from_user = None if is_self is None else _FakeUser(is_self)
        self.outgoing = outgoing


def test_own_message_in_saved_messages():
    """Pyrogram Saved Messages'ni outgoing DEB HISOBLAMAYDI — asosiy nosozlik."""
    assert voicecmd.is_own_message(_FakeMsg(is_self=True, outgoing=False))


def test_own_message_in_normal_chat():
    assert voicecmd.is_own_message(_FakeMsg(is_self=True, outgoing=True))


def test_own_message_rejects_others():
    assert not voicecmd.is_own_message(_FakeMsg(is_self=False, outgoing=False))


def test_own_message_rejects_no_user():
    assert not voicecmd.is_own_message(_FakeMsg(is_self=None))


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
