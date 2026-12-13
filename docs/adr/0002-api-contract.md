# ADR 0002 — Public API contract and schema versioning

The public shape is `Question.question` in and `Answer.content` out, fixed in Week 3.

- **Status:** Accepted (Week 3), amended Week 4
- **Date:** 2026-12-13

## Context

The capstone API (`api/main.py`) exposes `/ask` (streaming) and `/ask_batched` (JSON). Clients depend on the request and response field names. In Week 4 the internals changed (tool-calling, real streaming, real cost), and more changes will follow, so we need a written rule for what may change without breaking clients.

## Decision

### Contract

- Request: `Question` with one field, `question` (string, 1 to 2000 characters).
- Response: `Answer` with `content`, `cost_usd`, `retries`, `word_count`, `confidence`, `sources`, `schema_version`.

### Schema versioning

1. Every `Answer` carries a `schema_version` field. The current version is `v1`.
2. **Additive changes ship under the current version.** These are: adding a new optional field that has a default, adding a new endpoint on a different path, or swapping the model or other internals without changing the response shape.
3. **Breaking changes ship as a new version (`v2`).** These are: removing a field, renaming a field, or changing a field's type. The new version runs alongside the old one for at least two weeks before the old one is retired.
4. Clients may ask for a specific version with a request header or a query parameter. If they do not ask, they get the oldest version still supported, so existing clients never change behaviour by surprise.

### Cost budget

- Average cost must stay at or below **$0.01 per capstone answer**, measured from `response.usage` via `src/pipeline/cost.py`.
- Week 4 measurement (see `docs/lab4-model-comparison.md`): `gpt-4o-mini` averaged $0.000252 per answer and `gpt-4o` $0.003684. The default model is `gpt-4o-mini`.

## Week 4 note

All Week 4 changes were additive — three new fields with defaults (`confidence`, `sources`, `schema_version`) and internal upgrades only — so the Week 3 contract held and the API stays on `v1`.

## Consequences

- Clients written against Week 3 keep working unchanged.
- Any future change must be classified as additive or breaking before it merges; breaking changes need a `v2` plan and a two-week overlap.
- Model choices are checked against the cost budget before becoming the default.