# Scenario results: expected vs actual alerts (real run of scripts/results_table.py)
# date: 2026-12-22T05:53Z, commit 8077a54

| Scenario | Expected alerts | Actual alerts (severity, status, time) | Evidence frames | Gate pass-rate | Match |
|---|---|---|---|---|---|
| s01_truck_twice | UNKNOWN_VEHICLE_REPEAT | UNKNOWN_VEHICLE_REPEAT (medium, open, 15:00:00) | s01_truck_twice-0001,s01_truck_twice-0002 | 100.0% (2/2) | yes |
| s02_loiter_gate | LOITER_GATE | LOITER_GATE (high, open, 00:01:00) | s02_loiter_gate-0001,s02_loiter_gate-0004,s02_loiter_gate-0007 | 36.8% (7/19) | yes |
| s03_known_staff | none | none | - | 100.0% (1/1) | yes |
| s04_after_hours_vehicle | AFTER_HOURS_VEHICLE, GARAGE_NIGHT_ANOMALY | AFTER_HOURS_VEHICLE (medium, open, 02:00:00); GARAGE_NIGHT_ANOMALY (medium, open, 02:00:00) | s04_after_hours_vehicle-0001; s04_after_hours_vehicle-0001 | 100.0% (1/1) | yes |
| s05_fence_then_gate | FENCE_THEN_GATE | FENCE_THEN_GATE (critical, open, 22:04:00) | s05_fence_then_gate-0001,s05_fence_then_gate-0002 | 100.0% (2/2) | yes |
| s06_smoke | SAFETY_SMOKE | SAFETY_SMOKE (critical, open, 11:00:00) | s06_smoke-0001 | 100.0% (1/1) | yes |
| s07_battery_geofence | DRONE_BATTERY_LOW, GEOFENCE_BREACH | DRONE_BATTERY_LOW (high, open, 12:00:01); GEOFENCE_BREACH (high, open, 12:00:01) | telemetry; telemetry | n/a (telemetry only) | yes |
| s08_heartbeat_loss | HEARTBEAT_LOSS | HEARTBEAT_LOSS (high, open, 12:00:15) | telemetry | n/a (telemetry only) | yes |
| s09_alert_storm | LOITER_GATE | LOITER_GATE (critical, escalated, 00:01:00) | s09_alert_storm-0001,s09_alert_storm-0031,s09_alert_storm-0061 | 3.5% (21/601) | yes |
| s10_static_gate | none | none | - | 3.4% (34/1000) | yes |
