# bot-aibot: rules for people and agents

## Delivery

- `main` changes only through a pull request with green CI. Never push to `main` directly
  (`git config core.hooksPath .githooks` enables the guard; the repository has no server rule).
- Conventional Commits.
- Before a pull request: `uv run ruff format .`, `uv run ruff check .`, `uv run mypy`,
  `uv run pytest`. New or changed lines need 80% test coverage (CI: diff-cover).
- Dependencies are exact pins plus `uv.lock`. The torch CPU index is declared in `pyproject.toml`.

## Layout

- `src/aibot/config.py`: settings from `.env`, `session.txt` and the environment.
- `src/aibot/runtime/`: entry points (`main.py` the bot, `login.py`, `extract_mem.py`).
- `src/aibot/modules/{persona,archive,voice,guardrails}/`: the features.
- `src/aibot/infrastructure/`: SQLite state (`store.py`) and monitoring (`observability/`).
- `src/aibot/i18n/locales/{uz,ru,en}/`: Fluent texts for the monitoring status.
- Tests: `tests/characterization/` freezes behaviour; `tests/` covers archive, voice and the state.

## Data and behaviour

- `.env`, `session.txt`, `aibot.db`, `facts.md` are read from the repository root and never committed.
- Replies are never added to the persona corpus (the bot must not learn from its own output).
- Guardrail topics (money, promises, secrets) never get an automatic reply; the owner is signalled.

## Safety

- The bot speaks from a real account: any change to the guardrails or the reply logic needs a
  test that proves the topic is still handed over.
- Never log or report tokens, session strings, phone numbers or private messages.
