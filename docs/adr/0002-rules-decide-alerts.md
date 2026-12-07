# ADR-2: Alerts are pure code
**Status:** accepted. **Decision:** the YAML rule engine is the only thing that creates alerts. Models may write captions and
`recommended_action` text; they never return "fire this alert". Explanations are templates naming rule, entity, zone, time and evidence frames.
**Why:** determinism and auditability (S1-S10 are exact), no hallucinated alerts, no cost on the hot path.
**Trade-off:** rules need explicit configuration; the VLM cannot discover novel threats on its own.