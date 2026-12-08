#!/usr/bin/env python3
"""Mavjud korpusga embedding hisoblaydi — QAYTA crawl QILMAYDI.

build_persona'ni overlap-rejimda (sentence-transformers'siz) ishlatgan bo'lsangiz,
keyin u o'rnatilgach shu skript embedding'larni to'ldiradi (tarixni qayta o'qimasdan).
"""

from aibot.infrastructure.persona_store import SqlPersonaStore
from aibot.modules.persona.application import persona

persona.use_store(SqlPersonaStore())
persona.init()
n = persona.build_embeddings()
print(f"✅ Embedding hisoblandi: {n}. Korpus jami: {persona.count()}.")
