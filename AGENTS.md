# Agent notes

Drone Security Analyst PoC. Read `docs/spec.md` first.

## Commands
- Tests (offline, no key): `python -m pytest` &nbsp;|&nbsp; lint: `python -m ruff check .`
- Seed demo DB: `python scripts/seed_demo.py` &nbsp;|&nbsp; run: `python scripts/run_server.py` (port 8000)
- Web: `cd web && npm install && npm run build` (FastAPI serves `web/dist`)
- Live OpenRouter test (optional, spends one free call): `python -m pytest -m live`

## Hard rules
1. **Alerts are pure code.** Only `rules/engine.py` + `rules/alerts.py` create alerts. LLM/VLM output may become captions or
   `recommended_action`, never "fire this alert".
2. **No wall clock in the pipeline.** Use scenario timestamps. Never call `datetime.now()` in `pipeline.py`, `rules/`, `memory/`.
3. **No network in tests.** `tests/conftest.py` blocks non-loopback sockets. Live tests carry `@pytest.mark.live`.
4. **OpenRouter: `:free` models only**, disk-cached, daily budget (default 40), response validated before caching.
5. **Do not snapshot model prose.** Assert counts, ids and citations.
6. Routes in `api/main.py` call services (`runtime`, `Indexer`, `agent`); no rule logic in routes.

## Layout
`src/analyst/{ingest,perception,memory,rules,index,agent,llm,api}`, `config/` (property, rules, allowlist, zones),
`scenarios/` (S01-S10, each with an `expected:` block that the tests read), `scripts/`, `web/`, `docs/`.