# AI usage log

| When | Tool | What it did | What I checked / changed |
|---|---|---|---|
| M0-M7 first pass | Cursor | Generated the package, models, config, ten scenarios, rules, index, API, agent, OpenRouter client | Ran all scenarios by hand: alerts already matched the `expected:` blocks |
| Audit session | Claude Code | Read every module, ran ruff and the scenarios, wrote the test suite (75 offline tests), docs, dashboard, Dockerfile | See the issues below |

## Problems found in the first pass and fixed
1. **Missing-object hallucination (M6).** The agent's fallback returned vector neighbours for any query, so "Was there a helicopter?"
   would have cited unrelated frames. Now existence is lexical-only; vector hits need a score floor. Tests: helicopter, bulldozer, zebra -> "Nothing matched".
2. **Subject extraction (M6).** "How many times did the bulldozer enter?" extracted the verb "enter". Replaced with a filler-word list.
3. **Cache poisoning (M7).** The client cached a JSON reply before validating it, so a malformed reply would be served forever. Now validate, then cache.
4. **Budget reset (M7).** The call counter lived in memory. Now persisted per day in `data/llm_cache/budget.json`.
5. **`seed_demo.py` deleted `data/`** including the clip fixture and LLM cache. Now removes only `demo.sqlite*` and `qdrant/`.
6. **Qdrant (M5).** `index/__init__.py` duplicated `vector.py` and created the collection unconditionally; point ids were a per-process counter
   (collisions after restart); a dimension change silently reused old points. Now stable hash ids, dimension check, wipe-and-reopen.
7. **Thread safety (M5).** One SQLite connection was shared across FastAPI worker threads; now every public `Indexer` method takes a lock.
8. **Path traversal.** `POST /runs` accepted `../x` as a scenario id; now `^[A-Za-z0-9_]+$`.
9. **Low-confidence boundary.** Unparseable text scored 0.4 while the pipeline discards `< 0.4`; now 0.3.
10. **Stale text.** An escalated alert still said "(high)" in its explanation; now rewritten.

## Not done by AI / still manual
- No real driveway clip was downloaded or captioned (needs a key, `opencv`, and a CC clip); the fixture captions are placeholders.
- Docker build was not run in the authoring environment (no Docker installed).