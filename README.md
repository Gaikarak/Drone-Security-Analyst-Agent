# Drone Security Analyst (PoC)

A property-security analyst for drone feeds. Perception turns frames into observations; entity memory tracks who was
where; **a rule engine (pure code) decides alerts**; an offline agent answers questions with frame citations.
OpenRouter vision/LLM calls are optional enrichment, so the demo and every test run with zero API calls.

```powershell
python -m venv .venv; .\.venv\Scripts\pip install -r requirements-dev.txt
python -m pytest                      # 75 offline tests
python scripts/seed_demo.py           # SQLite run + Qdrant folder in data/
cd web; npm install; npm run build; cd ..
python scripts/run_server.py          # http://localhost:8000
```

Docs: [spec](docs/spec.md) · [architecture](docs/architecture.md) · [ADRs](docs/adr) · [AI usage log](docs/ai-usage-log.md) ·
[report notes](docs/report-notes.md). Optional: set `OPENROUTER_API_KEY` for `scripts/seed_clip.py` and `rephrase` on `/ask`.