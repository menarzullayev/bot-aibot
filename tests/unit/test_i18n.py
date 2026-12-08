"""Fluent catalogues: same keys in uz, ru and en; a missing language falls back (0007.16)."""

from pathlib import Path

from aibot.i18n import LOCALES, LOCALES_DIR, RESOURCES, load


def _keys(locale: str) -> set[str]:
    text = (LOCALES_DIR / locale / RESOURCES[0]).read_text(encoding="utf-8")
    return {line.split("=", 1)[0].strip() for line in text.splitlines() if " = " in line}


def test_every_language_has_the_same_keys() -> None:
    reference = _keys("en")
    for locale in LOCALES:
        assert _keys(locale) == reference, locale


def test_uz_is_the_default_and_renders() -> None:
    assert load().format_value("monitoring-on") == "Monitoring yoqilgan."


def test_en_message_names_the_env_vars() -> None:
    text = load("en").format_value("monitoring-off")
    assert "HC_PING_KEY" in text
    assert "SENTRY_DSN" in text


def test_locale_dir_exists() -> None:
    assert isinstance(LOCALES_DIR, Path)
    assert LOCALES_DIR.is_dir()
