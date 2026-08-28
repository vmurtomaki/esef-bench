# COVERAGE — standard-tag coverage at frame scale (Arm A)

EVAL.md §11 sha: 6b11d3b6c0e9addb3b0a2b7ae139334990ea193d
Evaluated: 2026-08-28T02:41:53+03:00

Frame drawn: 148 issuers | indexed: 147 | fetch/parse failures: 1 | cells: 882

**Pooled standard-tag coverage: 93.9%** (95% cluster-bootstrap CI 91.8%–95.7%, 147 issuer clusters)

The rate is conditional on the filing being fetchable and parseable; 1 of 148 frame members are not in the denominator and are enumerated in `reports/G5.md`.

## Headline rates

| Class | Cells | Rate |
| --- | --- | --- |
| STANDARD_TAG | 828 | 93.9% |
| NOT_STANDARD_TAG (ABSENT or EXTENSION_TAG, not separable) | 34 | 3.9% |
| EXCLUDED (all reason codes) | 20 | 2.3% |

## Per field

| Field | STANDARD_TAG | NOT_STANDARD_TAG | EXCLUDED | Coverage |
| --- | --- | --- | --- | --- |
| revenue | 132 | 4 | 11 | 89.8% |
| profit_loss | 144 | 0 | 3 | 98.0% |
| assets | 146 | 0 | 1 | 99.3% |
| equity | 144 | 0 | 3 | 98.0% |
| liabilities | 117 | 30 | 0 | 79.6% |
| cash_and_cash_equivalents | 145 | 0 | 2 | 98.6% |

## Per country

| Country | Issuers | Cells | STANDARD_TAG | Coverage |
| --- | --- | --- | --- | --- |
| FI | 147 | 882 | 828 | 93.9% |

The frame is FI-only by the 2026-08-27 scope resolution, so this table has one row by construction. It is not evidence of cross-country homogeneity.

## Exclusion table

| Reason code | Cells | Rate |
| --- | --- | --- |
| EXCL_PERIOD_MISSING | 5 | 0.6% |
| EXCL_PERIOD_WINDOW | 2 | 0.2% |
| EXCL_ENTITY_MISMATCH | 0 | 0.0% |
| EXCL_DIMENSIONED | 1 | 0.1% |
| EXCL_UNIT_NOT_MONETARY | 0 | 0.0% |
| EXCL_UNIT_MISMATCH | 0 | 0.0% |
| EXCL_DUPLICATE_DISAGREEMENT | 3 | 0.3% |
| EXCL_REVENUE_SUBSTITUTE_ONLY | 9 | 1.0% |
| EXCL_NIL_VALUE | 0 | 0.0% |

## Clustering

ρ̂ of the STANDARD_TAG indicator, one-way ANOVA ICC clustered by issuer: **0.1099** (reported raw, never clamped; the clamp in `src.power` exists only to protect DEFF, which Arm A does not use).

Cluster bootstrap: B=10,000, seed=20260827, issuers resampled with replacement, percentile interval at α=0.05. Mean cells per issuer: 6.00.

ρ̂ near 1 means coverage is an issuer-level property rather than a field-level one. It does not invalidate the rate; it means the effective sample size is closer to the issuer count than the cell count, which is what the interval above already reflects.

## Failed issuers

1 of 148 frame members failed to fetch or parse. Enumerated by LEI with exception type in `reports/G5.md`.
