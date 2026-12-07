# Spec

**Goal.** Given scripted or video frames and drone telemetry for one property, raise correct, explainable security alerts
and answer questions about what happened, with evidence.

**Property.** Zones `main_gate`, `garage`, `perimeter_fence`, `warehouse`, `dock`; operating window 06:00-20:00;
allowlist: one white Honda Civic (`config/known_entities.yaml`).

## Inputs
- Scenario YAML (`scenarios/`): text frames (`{color} {make} {model} at {zone}`, `{label} at {zone}`, `activity: smoke`,
  `empty {zone}`), optional `repeat`/`step_s`, telemetry windows or samples, and an `expected:` block used by tests.
- Telemetry at 1 Hz: lat/lon, alt, heading, battery, dock state; zone resolved by shapely point-in-polygon.
  A point outside `property` has zone `null` (geofence breach).

## Pipeline
frame -> gate -> perceiver -> `Observation` -> entity resolver -> scene state -> rule engine -> alert manager -> SQLite/Qdrant -> API/UI.
Time is virtual: a 3-minute loiter runs instantly.

## Rules (`config/rules.yaml`)
`zone_dwell`, `presence_in_window`, `repeat_visit`, `sequence`, `activity_match`, `telemetry_threshold`, `heartbeat_loss`,
`anomaly_vs_baseline`. Dedupe key `(rule_id, entity_id, zone)`; repeats inside the window escalate severity once per step
instead of adding rows. `suppress_if_known` drops allowlisted entities.

## Scenarios and required outcomes
| ID | Behaviour | Required result |
|---|---|---|
| S01 | blue F150 at 09:00 and 15:00 | 1 entity, 2 visits, `UNKNOWN_VEHICLE_REPEAT` |
| S02 | person at gate after midnight, 3 min | one `LOITER_GATE`, high, at 00:01:00 |
| S03 | white Civic at 14:00 | no alert (allowlisted) |
| S04 | grey Camry in garage 02:00 | `AFTER_HOURS_VEHICLE` + `GARAGE_NIGHT_ANOMALY` |
| S05 | fence then gate within 300 s | `FENCE_THEN_GATE`, critical, same entity |
| S06 | smoke at warehouse | `SAFETY_SMOKE`, critical |
| S07 | battery 12%, outside property | `DRONE_BATTERY_LOW` + `GEOFENCE_BREACH` |
| S08 | 15 s telemetry gap | `HEARTBEAT_LOSS` |
| S09 | 10-minute loiter | exactly one alert, escalated to critical |
| S10 | 1000 identical frames | no alert, gate pass-rate < 15%, all 1000 frames still indexed |

## Query surface
`POST /runs`, `GET /runs/{id}/{frames,entities,visits,alerts,telemetry,summary}`, `GET /stream` (SSE), `POST /ask`, `GET /health`.
Exact counts come from SQLite; Qdrant only reranks/finds similar captions.

## Non-goals
YOLO/ByteTrack code (documented slot only), NATS/Redis/Postgres/K8s, online baseline learning, face/plate blurring, Slack.