# RankPilot Prototype Contracts

This document defines the additive Day 1 contract foundation. It does not claim that criterion scoring or correction verification is implemented. Existing SEO/AEO analyzers and API fields remain authoritative until their respective implementation tasks are integrated.

## Backward-compatible API fields

The API continues to return `url`, `seo_score`, `aeo_score`, `issues`, and `recommendations`. New response fields are additive:

- `aeo_criteria`
- `aeo_readiness_score`
- `aeo_evidence_coverage`
- `aeo_coverage_adjusted_score`
- `seo_rule_results`
- `correction_verifications`
- `ai_status`

An empty result list means no new structured result was produced; it does not mean all checks passed. `null` score fields mean the corresponding measurement was not produced. Percentage fields use floating-point values; implementations should not round them before serialization.

## AEO criteria and measurements

| Criterion ID | Weight |
|---|---:|
| `aeo.heading_structure` | 20 |
| `aeo.question_like_content` | 20 |
| `aeo.content_depth` | 20 |
| `aeo.faq_signal` | 20 |
| `aeo.question_answer_structure` | 5 |
| `aeo.structured_data` | 5 |
| `aeo.freshness` | 5 |

Total weight is 95. Each evaluated criterion is `pass` or `fail` and must include evidence drawn from extracted page data. An `unavailable` criterion must include an unavailable reason and no fabricated evidence. If extraction succeeded and the expected page element/signal is absent, the result is `fail`, not `unavailable`. Extraction failure is not evidence that an element is absent.

For evaluated weight `E`, passed weight `P`, and total weight `T = 95`:

- `aeo_readiness_score = 100 * P / E`; `null` when `E == 0`.
- `aeo_evidence_coverage = 100 * E / T`; `0.0` when `E == 0`.
- `aeo_coverage_adjusted_score = 100 * P / T`; `null` when `E == 0`.

These are separate measurements. The existing `aeo_score` and issue strings retain their current formula and behavior.

## SEO rule identifiers

- `seo.title_present`
- `seo.meta_description_present`
- `seo.h1_present`
- `seo.images_alt`
- `seo.content_length`

The existing SEO score continues to award 20 points per passing rule. This contract does not add rules or change scoring.

## Corrective-action contract

Only these target-rule/operation pairs are supported:

| Target rule | Operation | Maximum value length |
|---|---|---:|
| `seo.title_present` | `set_title` | 200 |
| `seo.meta_description_present` | `set_meta_description` | 500 |
| `seo.h1_present` | `insert_h1` | 300 |

Actions contain `target_rule_id`, `operation`, and plain-text `value`. Unsupported or mismatched actions must be rejected. Never execute generated code or insert arbitrary HTML/JavaScript. Apply validated operations only to an isolated in-memory HTML copy.

Verification status:

- `verified`: the target rule originally failed, passes after re-extraction/re-analysis, and no previously passing SEO rule regresses.
- `rejected`: invalid/unsafe action, unresolved target, or a newly introduced regression.
- `unverifiable`: unsupported criterion, missing source HTML, or deterministic analysis cannot be completed.

`correction_verifications` contains the target rule ID, status, validated action when available, before score, simulated after score when available, target resolution, regressions, evidence and reason. A simulated score must never replace the real analysis score.

`ai_status` is one of `not_configured`, `generated`, `failed`, or `invalid_response`; `null` means the status was not produced.

## Module ownership and integration interfaces

| Owner | Owns | Interface |
|---|---|---|
| Member 1 — Crawler | `crawler/src/` | `CrawlerService.fetch_and_extract(url) -> PageData`; provide source HTML for offline re-extraction |
| Member 2 — SEO | `seo/src/` | `SEOAnalyzer.analyze(page_data) -> SEOResult`; later add rule results and deterministic verification |
| Member 3 — AEO | `backend/app/services/aeo_analyzer.py`, `backend/app/schemas/aeo.py` | `AEOAnalyzer.analyze(page_data) -> AEOResult`; later populate the criterion measurements |
| Member 4 — AI | `ai/src/` | Generate a schema-validated `CorrectiveAction`; no verification decisions |
| Member 5 — Frontend | `frontend/src/` | Consume optional snake_case API fields while retaining legacy response support |
| Member 6 — API/integration | `backend/app/api/`, `backend/app/schemas/`, `backend/app/services/analysis.py` | Preserve legacy response fields and integrate structured outputs |

The Day 1 schemas define interfaces only. Empty result collections and `null` metrics are not fabricated analysis results.
