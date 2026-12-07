# ADR-3: Virtual clock
**Decision:** rules and memory use scenario timestamps (naive local ISO). The pipeline never calls `datetime.now()` (a test greps for it).
A 3-minute loiter evaluates instantly; replay speed is only a UI/SSE pacing concern. **Consequence:** reproducible runs; the same
file always yields the same alert ids.