"""Fluent catalogues for uz (default), ru and en (0007.16)."""

from pathlib import Path

from fluent.runtime import FluentLocalization, FluentResourceLoader, resolver

# fluent.runtime 0.4.0 renders arguments over 1000 characters as an error: lift the limit (0007.16).
resolver.MAX_PART_LENGTH = 1_000_000

LOCALES = ("uz", "ru", "en")
LOCALES_DIR = Path(__file__).parent / "locales"
RESOURCES = ("common.ftl",)


def load(locale: str = "uz") -> FluentLocalization:
    """Messages in `locale`, falling back to uz, then ru, then en."""
    order = [locale, *(lang for lang in LOCALES if lang != locale)]
    loader = FluentResourceLoader(str(LOCALES_DIR / "{locale}"))
    return FluentLocalization(order, list(RESOURCES), loader)
