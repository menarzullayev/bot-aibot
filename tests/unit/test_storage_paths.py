"""Storage paths of the ported modules (0008.45), on the throwaway database of each test."""

import time

import numpy as np
import pytest
from aibot.infrastructure import store
from aibot.modules.archive.application import archive
from aibot.modules.persona.application import build_persona, persona


def test_store_flags_sets_and_takeover() -> None:
    store.kv_set("mode", "on")
    assert store.kv_get("mode") == "on"
    assert store.kv_get("missing", "dflt") == "dflt"
    store.block(5)
    store.unblock(5)
    store.block(6)
    assert store.blocked() == {6}
    store.vip_add(7)
    store.vip_del(7)
    store.vip_add(8)
    assert store.vips() == {8}
    store.chat_off(-100)
    store.chat_on(-100)
    store.chat_off(-200)
    assert store.chats_off() == {-200}
    store.takeover_set(-300, 5)
    assert store.takeover_active(-300) is True
    assert store.takeover_active(-999) is False


def test_store_history_contacts_and_escalations() -> None:
    store.hist_add(-1, "user", "salom")
    store.hist_add(-1, "assistant", "vaalaykum")
    assert store.hist_recent(-1, 10) == [
        {"role": "user", "content": "salom"},
        {"role": "assistant", "content": "vaalaykum"},
    ]
    assert store.contact_get(-1) == ("", 0)
    assert store.contact_bump(-1, "Ali") == 1
    assert store.contact_bump(-1, "Ali2") == 2
    store.contact_set_summary(-1, "do'st")
    assert store.contact_get(-1) == ("do'st", 2)

    store.esc_add(-1, 9, "Ali", "x" * 600, "refund")
    rows = store.esc_open()
    assert len(rows) == 1
    assert len(rows[0][3]) == 500
    store.esc_done(rows[0][0])
    assert store.esc_open() == []


def test_store_daily_counters_and_ping() -> None:
    store.stat_inc("replies")
    store.stat_inc("replies", 2)
    store.stat_inc("handoffs")
    assert store.stat_today() == {"replies": 3, "handoffs": 1}
    assert store.stat_range(7) == {"replies": 3, "handoffs": 1}
    store.ping()
    assert store.day_str(0).count("-") == 2
    assert store.day_str(int(time.time())) == time.strftime("%Y-%m-%d")


def test_archive_saves_updates_and_marks() -> None:
    archive.save_msg(1001, -500, 100, "text", "salom", 0)
    archive.save_msg(1001, -500, 100, "text", "BOSHQA", 0)  # repeat does not overwrite
    row = archive.get_msg(1001)
    assert row is not None
    assert row["text"] == "salom"
    archive.set_copy(1001, 2002, "copy")
    archive.set_stt(1001, "matn")
    archive.fill_meta(1001, 77, 55)
    archive.set_text(1001, "yangi")
    archive.add_edit(1001, 101, "salom")
    row = archive.get_msg(1001)
    assert row is not None
    assert (row["grp_msg_id"], row["method"], row["stt"]) == (2002, "copy", "matn")
    assert (row["from_id"], row["reply_to"], row["text"]) == (77, 55, "yangi")
    assert archive.mark_deleted(1001, 200) is not None
    assert archive.mark_deleted(424242, 200) is None
    assert archive.max_msg_id(-500) == 1001
    assert archive.get_msg(424242) is None


def test_archive_init_is_idempotent() -> None:
    archive.init()  # idempotent on the tables of this test's database
    archive.init()
    assert archive.max_msg_id(-999) == 0


class _FakeEmbedder:
    def encode(self, texts: list[str], normalize_embeddings: bool = True) -> np.ndarray:
        return np.array([[float(len(t)), 1.0] for t in texts], dtype=np.float32)


def test_persona_corpus_embeddings_and_retrieval(monkeypatch: pytest.MonkeyPatch) -> None:
    persona.init()
    persona.clear()
    persona.add(-1, 1, "salom dunyo", "ctx")
    persona.add(-1, 2, "xayr", "")
    assert persona.count() == 2

    # No embedder: token-overlap fallback answers.
    monkeypatch.setattr(persona, "_embedder", lambda: None)
    assert persona.build_embeddings() == 0
    monkeypatch.setattr(persona, "_MAT", None)
    assert persona.retrieve("salom", 1) == [("salom dunyo", "ctx")]

    # With an embedder: vectors are stored and the matrix answers by similarity.
    monkeypatch.setattr(persona, "_embedder", lambda: _FakeEmbedder())
    assert persona.build_embeddings() == 2
    assert persona.build_embeddings() == 0  # nothing left without an embedding
    found = persona.retrieve("hello", 1)
    assert len(found) == 1


def test_build_persona_preview_prints_the_latest_samples(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    persona.init()
    persona.clear()
    persona.add(-1, 1, "birinchi", "")
    persona.add(-1, 2, "ikkinchi", "")
    build_persona._preview(limit=1)
    out = capsys.readouterr().out
    assert "ikkinchi" in out
    assert "birinchi" not in out
