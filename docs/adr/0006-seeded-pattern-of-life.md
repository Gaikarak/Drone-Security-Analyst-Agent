# ADR-6: Seeded baseline, no online learning
**Decision:** the pattern-of-life histogram (active hours per zone and label) lives in `config/property.yaml`, so S4's
`GARAGE_NIGHT_ANOMALY` at 02:00 is deterministic. **Out of scope:** learning the baseline online (needs weeks of data and drift handling).