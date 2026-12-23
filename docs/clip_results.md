# Real-video test results

Both clips ran through the same pipeline as the scripted scenarios (entities, rules, summaries). Alerts come only from
`rules/engine.py`; the VLM supplied captions, detections and activity tags. The extracted rows are frozen in
`data/clip_runs/` and loaded by `scripts/seed_demo.py`, so the demo needs no key to show them. The source footage
belongs to a third party and is not included. Virtual clock 2026-06-01 from 02:00:00 (night).

| Run id | Source | Frames (1 fps) | Entities | Alerts |
|---|---|---|---|---|
| `clip_video_36386` | Video-36386.mp4, cars at the gate | 28 | 2 (Black vehicle, Dark red vehicle) | 4 medium |
| `clip_video_32678` | Video-32678.mp4, first 10 s, fence | 11 | 2 (two separate people) | 1 critical |

## clip_video_36386 (vehicles at the gate)
- Each car got its own entity; makeless vehicles with overlapping colour words merge instead of splitting.
- Per entity: `AFTER_HOURS_VEHICLE` (present outside the operating window) and `GARAGE_NIGHT_ANOMALY`
  (hour 02 outside the seeded baseline). Alerts fire at 02:00:15 and 02:00:16, when each car is first confirmed.

## clip_video_32678 (suspicious activity at the fence)
- Two people in one frame stay two entities.
- `INTRUSION_ATTEMPT` (critical) at 02:00:05: `climbing` / `forced_entry` seen in 2 frames within 10 s.
  One noisy frame alone does not fire it.

## Limits
- Only the first 10 s of clip 2 were captioned; the free OpenRouter quota is about 50 calls/day.
- Free-model tags are noisy; colour drift can still split one car into two entities.
- Model prose is not asserted anywhere; tests check counts, ids and rule ids (`tests/integration/test_clip_runs.py`).
