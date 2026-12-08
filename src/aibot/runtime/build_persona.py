"""Entry point: python -m aibot.runtime.build_persona — builds the persona corpus (0008.45).

The application module does not import infrastructure; this composition root installs the SQL
store and runs the corpus builder.
"""

import asyncio

from aibot.infrastructure.persona_store import SqlPersonaStore
from aibot.modules.persona.application import build_persona, persona


def run() -> None:
    persona.use_store(SqlPersonaStore())
    asyncio.run(build_persona.main())


if __name__ == "__main__":
    run()
