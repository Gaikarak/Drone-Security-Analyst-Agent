# Drone Security Analyst (PoC)

[![CI](https://github.com/Gaikarak/Drone-Security-Analyst-Agent/actions/workflows/ci.yml/badge.svg?branch=dev)](https://github.com/Gaikarak/Drone-Security-Analyst-Agent/actions/workflows/ci.yml)

A property-security analyst for drone feeds. Perception turns frames into observations; entity memory tracks who was
where; **a rule engine (pure code) decides alerts**; an offline agent answers questions with frame citations.
OpenRouter vision/LLM calls are optional enrichment, so the demo and every test run with zero API calls.

```powershell
python -m venv .venv; .\.venv\Scripts\pip install -r requirements-dev.txt
python -m pytest                      # 90 offline tests
python scripts/seed_demo.py           # SQLite run + Qdrant folder in data/
cd web; npm install; npm run build; cd ..
python scripts/run_server.py          # http://localhost:8000
```

Docs: [spec](docs/spec.md) · [architecture](docs/architecture.md) · [ADRs](docs/adr) · [AI usage log](docs/ai-usage-log.md) ·
[report notes](docs/report-notes.md). Optional: set `OPENROUTER_API_KEY` for `scripts/seed_clip.py` and `rephrase` on `/ask`.

## Evidence

- CI runs lint and all offline tests on every push (Python 3.11 and 3.12) and prints the scenario table in the job summary.
- [Scenario results](docs/proof/scenario-results.md): ten scripted scenarios, each with its expected alerts, the alerts the rule engine actually raised, the evidence frames and a match column (10 of 10 match).
- [Recorded local test run](docs/proof/test-run.txt): 90 passed.

<a href="https://github.com/Gaikarak"><img src="https://raw.githubusercontent.com/Gaikarak/relapse/main/docs/images/signature.svg" alt="Designed and developed by Ak" width="260"></a>
