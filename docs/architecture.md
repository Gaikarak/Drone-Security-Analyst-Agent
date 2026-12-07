# Architecture

```mermaid
flowchart LR
  scen[Scenario YAML] --> pipe[Pipeline, virtual clock]
  clip[Video clip] --> gate[Frame gate]
  gate --> pipe
  pipe --> perc[Perceiver]
  perc --> textP[TextScene regex]
  perc --> vlmP[OpenRouter VLM + cache]
  textP --> er[Entity resolver]
  vlmP --> er
  er --> rules[Rule engine]
  rules --> alerts[Alert manager]
  er --> idx[SQLite + Qdrant]
  alerts --> api[FastAPI + SSE]
  idx --> api
  api --> ui[React dashboard]
```

| Module | Responsibility |
|---|---|
| `ingest/` | scenario loader, frame/telemetry expansion, zones (shapely), frame gate |
| `perception/` | `Perceiver` protocol; `TextScenePerceiver` (regex); `VlmPerceiver` (pydantic-validated) |
| `memory/` | `EntityResolver` (entities, visits, sightings), `SceneState` (who is where now), `Baseline`, hierarchical summaries |
| `rules/` | `RuleEngine` (YAML rules) and `AlertManager` (dedupe, cooldown, escalation) |
| `index/` | SQLite tables, `VectorStore` protocol, Qdrant store, hash/fastembed embedders |
| `agent/` | read-only tools + offline composer; optional grounded rephrase |
| `llm/` | OpenRouter client: free models, cache, daily budget, validation |
| `api/` | FastAPI routes (services only) and SSE replay; serves `web/dist` |

**Gate.** Unchanged frames are skipped, a heartbeat frame still goes through every `gate.heartbeat_s` (30 s). Skipped frames
still get a `frames` row (`gated=1`, `observation_ref` = last processed frame), so counts and search stay complete.

**Entities.** Type must agree; vehicles merge only when make agrees and model/colour do not contradict, unless the plate matches.
Persons without attributes merge only when exactly one recent person exists. A gap > `visit_gap_s` (30 min) opens a new visit.

**Summaries.** Level 1 per minute (from non-gated captions), level 2 per hour (from minute texts), level 3 one sentence for the
run (entities, zones, alerts).

**Search.** SQL filters (time, label, zone) first; lexical matches are exact; Qdrant (run + zone payload filter, score floor)
only adds similar captions. The agent uses lexical-only search so it can never "find" an object that is not in a caption.

**Scale path (M9, not code).** Replace `TextScenePerceiver` with a YOLO + ByteTrack perceiver behind the same protocol;
shard by `property_id` (one pipeline + one Qdrant collection per property); keep SQLite -> Postgres as a swap behind `Indexer`.
The gate already cuts model calls by ~96% on static scenes (S10: 34 of 1000 frames processed).