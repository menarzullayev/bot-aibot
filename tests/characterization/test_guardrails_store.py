"""Characterisation of the guardrail keyword check and the state store (0008.17).

Expected values were produced by the code before the L3 move. The store tests use a
temporary SQLite file, never the owner's aibot.db.
"""

import pytest
from aibot.infrastructure import store
from aibot.infrastructure.store import (
    block,
    blocked,
    hist_add,
    hist_recent,
    init,
    kv_get,
    kv_set,
    unblock,
    vip_add,
    vips,
)
from aibot.modules.guardrails.domain.guardrails import check


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("salom", set()),
        ("narx qancha?", {"pul/moliya"}),
        ("ertaga uchrashamiz", {"va'da/majburiyat"}),
        ("parol bering", {"maxfiy/shaxsiy"}),
    ],
)
def test_check_flags_the_guarded_topics(text: str, expected: set[str]) -> None:
    assert check(text) == expected


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB_PATH", str(tmp_path / "aibot.db"))
    init()
    return tmp_path


def test_kv_round_trip_and_default(state):
    assert kv_get("missing", "dflt") == "dflt"
    kv_set("mode", "on")
    assert kv_get("mode") == "on"


def test_block_and_unblock(state):
    block(42)
    assert 42 in blocked()
    unblock(42)
    assert 42 not in blocked()


def test_vips_are_kept(state):
    vip_add(7)
    assert vips() == {7}


def test_history_keeps_the_latest_turns_in_order(state):
    hist_add(1, "user", "a")
    hist_add(1, "assistant", "b")
    hist_add(1, "user", "c")

    rows = hist_recent(1, 2)

    assert [r["content"] for r in rows] == ["b", "c"]
