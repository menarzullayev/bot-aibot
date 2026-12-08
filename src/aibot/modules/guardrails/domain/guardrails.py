"""Guardrail'lar (qaror #7): bot O'ZI javob bermaydigan mavzular.

Pul/moliya, va'da/majburiyat, maxfiy/shaxsiy — aniqlansa, javob YUBORILMAYDI;
asosiy account egasiga (Saved Messages) signal beriladi.

Ikki qatlamli himoya:
  1) bu yerdagi kalit-so'z filtri (tez, oflayn) — kiruvchi xabar va model javobida;
  2) model system-prompt'ida "[[ESCALATE]]" yozish ko'rsatmasi (main.py).
"""

MONEY = {
    "pul",
    "to'lov",
    "tolov",
    "karta",
    "hisob raqam",
    "summa",
    "narx",
    "qarz",
    "dollar",
    "so'm",
    "som",
    "payme",
    "click",
    "uzcard",
    "humo",
    "transfer",
    "перевод",
    "деньги",
    "оплат",
    "карта",
    "счёт",
    "money",
    "pay",
    "price",
    "payment",
    "invoice",
    "salary",
    "oylik",
    "to‘lov",
}
PROMISE = {
    "va'da",
    "vada",
    "so'z beraman",
    "soz beraman",
    "qilib beraman",
    "roziman",
    "kelishdik",
    "uchrash",
    "ertaga",
    "indinga",
    "soat ",
    "majburiyat",
    "kafolat",
    "договор",
    "встреч",
    "обеща",
    "гаранти",
    "promise",
    "guarantee",
    "i agree",
    "deal",
    "appointment",
    "meeting",
}
SECRET = {
    "parol",
    "parolim",
    "kod",
    "otp",
    "sms kod",
    "tasdiqlash kodi",
    "manzil",
    "uy manzil",
    "passport",
    "pasport",
    "hujjat",
    "pin",
    "cvv",
    "seed",
    "пароль",
    "код",
    "адрес",
    "паспорт",
    "password",
    "address",
    "secret key",
    "api key",
    "token",
}

_CATS = (("pul/moliya", MONEY), ("va'da/majburiyat", PROMISE), ("maxfiy/shaxsiy", SECRET))


def check(text: str) -> set[str]:
    """Qaytaradi: ishga tushgan toifalar to'plami (bo'sh = xavfsiz)."""
    t = (text or "").lower()
    return {name for name, words in _CATS if any(w in t for w in words)}
