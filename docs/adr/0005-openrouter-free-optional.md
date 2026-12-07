# ADR-5: OpenRouter is optional enrichment on free models
**Context:** free models allow ~20 requests/minute and ~50/day until credits are bought. **Decision:** `:free` models only, no paid
fallback (a rate limit can never bill), a persisted daily budget (default 40), a disk cache keyed by models + prompt + image hash,
at most two attempts per request (first model plus one retry), and a JSON-schema `response_format` with `provider.require_parameters`.
Output is validated with pydantic **before** it is cached; a failure becomes a low-confidence caption with no detections, so a wrong
make string can never create an entity or an alert. **Quota failure mode at 50/day:** `BudgetError`/`OfflineError` -> low-confidence
caption; the committed demo and all tests are unaffected.