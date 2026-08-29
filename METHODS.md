# METHODS

Arm A. The analysis plan is `EVAL.md` §11, frozen 2026-08-27 before any scaled coverage
number existed. This file restates it in one place; where the two differ, `EVAL.md` is
authoritative. Every number here is reproduced from a generated report and is checked by
stage 10 of `scripts/precommit.ps1`.

## 1. Estimand

P(cell is STANDARD_TAG), where a cell is one (issuer, field) pair and field ranges over
the six concepts of §6 below.

EXCLUDED cells stay in the denominator. The quantity of interest is the probability that
a mandated IAS 1 aggregate is machine-readable as a standard tag, not that probability
conditional on the cell being classifiable; conditioning on classifiability would define
away part of the finding. This is the G1 denominator unchanged, so the n=20 pilot figure
(112 of 120, 93.3%) and the frame figure (828 of 882, 93.9%) are directly comparable.

## 2. Unit and frame

The unit of observation is the (issuer, field) cell. The unit of sampling is the issuer,
identified by LEI.

The frame is the sorted set of distinct LEIs with at least one filing carrying country
FI on filings.xbrl.org, minus the financial-sector blocklist, with no prefix truncation.
`country` is a per-filing attribute — the submission market, not the issuer's home
market — so each issuer contributes exactly one filing, its latest FI one, and a
cross-market filer cannot appear twice.

Three sets are recorded in three tables:

| Set | Table | Count |
| --- | --- | --- |
| Drawn frame F, written before any download | `frame` | 148 |
| Fetch and parse failures X | `fetch_failure` | 1 |
| Indexed frame I = F − X | `filing` | 147 |

The denominator is 6·|I| = 882, not 6·|F|. G5 asserts |I| + |X| = |F| with no LEI in
both tables and no `filing` row outside `frame`. The rate is therefore **conditional on
fetchability**, which is stated in the headline of `reports/COVERAGE.md` rather than in a
footnote, and the single failure is published by LEI with its exception type in
`reports/G5.md`. No imputation is performed.

## 3. Cluster, and the justification that did not survive measurement

The cluster is the issuer. `EVAL.md` §5.2 justified this by shared layout template,
tagging vendor, filing language and house numeric formatting, which predicts an ICC near
1.

Measured, it is not: ρ̂ = **0.1099** for the STANDARD_TAG indicator, one-way ANOVA ICC
clustered by issuer, reported raw and never clamped. Coverage is closer to a field-level
property than an issuer-level one — `revenue` and `liabilities` carry almost all the
failures, across issuers, rather than whole issuers tagging badly.

Clustering on the issuer is still the right choice: the design effect at this ρ̂ is
1 + 5·0.11 = 1.55, and the cluster-bootstrap interval is about 1.24× the i.i.d. width
(`DEVLOG.md`, Phase 4). Reporting an i.i.d. binomial interval would understate. But the
stated *reason* for clustering is not the reason the data supports, and `EVAL.md` §9's
third falsifier — ρ̂ approaching 1 leaves no achievable corpus — does not fire.

## 4. Estimator and interval

Point estimate: pooled rate p̂ = Σ s_g / Σ n_g over indexed issuers g, where s_g is that
issuer's STANDARD_TAG cells and n_g its cells. Unweighted by issuer size. Mean cells per
issuer: 6.00.

Interval: non-parametric cluster bootstrap over issuers. Resample |I| issuers with
replacement, each contributing all of its cells; recompute p̂; take the percentile
interval. B = **10,000**, seed **20260827**, α = **0.05**. Degenerate resamples are
retained, not discarded.

Result: **93.9%**, 95% CI **91.8%–95.7%**, 147 issuer clusters.

No i.i.d. interval is reported anywhere. `wilson_ci` exists only so the pre-registered
widening assertion in `EVAL.md` §9.1 has a comparator in the test suite: on synthetic
data with ρ→1 the cluster bootstrap must be materially wider than the binomial interval,
or the resampling is resampling cells instead of issuers.

## 5. Exclusion codes and counts

Over 882 cells. From `reports/COVERAGE.md` and `reports/G6.md`.

| Reason code | Cells | Rate |
| --- | --- | --- |
| `EXCL_PERIOD_MISSING` | 5 | 0.6% |
| `EXCL_PERIOD_WINDOW` | 2 | 0.2% |
| `EXCL_ENTITY_MISMATCH` | 0 | 0.0% |
| `EXCL_DIMENSIONED` | 1 | 0.1% |
| `EXCL_UNIT_NOT_MONETARY` | 0 | 0.0% |
| `EXCL_UNIT_MISMATCH` | 0 | 0.0% |
| `EXCL_DUPLICATE_DISAGREEMENT` | 3 | 0.3% |
| `EXCL_REVENUE_SUBSTITUTE_ONLY` | 9 | 1.0% |
| `EXCL_NIL_VALUE` | 0 | 0.0% |
| **Total EXCLUDED** | **20** | **2.3%** |

Two of these carry substance rather than mechanics. `EXCL_REVENUE_SUBSTITUTE_ONLY` fires
where an issuer tags `RevenueFromContractsWithCustomers` and no base `Revenue` total;
substitution is forbidden, so the cell is excluded rather than filled. All 5
`EXCL_PERIOD_MISSING` cells are a single issuer whose `fy_end` is derived faithfully from
three facts in the filing itself carrying a period ending in 2031 (`DEVLOG.md`,
Milestone 22); Arm A was deliberately not re-run for it, since the correction moves
coverage inside the published interval and re-drawing a frame after a number is visible
is the failure recorded in Milestone 5.

The remaining non-standard cells are classified NOT_STANDARD_TAG: 34 cells, 3.9%.
`EXTENSION_TAG` and `ABSENT` are not separable from xBRL-JSON without anchor resolution,
which is out of scope, so they are recorded jointly, with the count of dimensionless
monetary issuer-namespace facts in the current-period context reported as a non-gating
upper bound on extensions.

## 6. The six concepts and their provenance

Concept strings were resolved by parsing the element table of the ESEF regulatory
technical standard — `Commission Delegated Regulation (EU) 2019/815`, consolidated text
as applicable from `2025-01-01`, `CELEX 02019R0815-20250101`, **Annex VI** — rather than
from recall. Each row of that table carries prefix, element name, item type with period
type and balance, label, and IFRS reference; the reference column per field is in
`SCHEMA.md`.

| Field key | Local name | Period type | Balance |
| --- | --- | --- | --- |
| `revenue` | `Revenue` | duration | credit |
| `profit_loss` | `ProfitLoss` | duration | credit |
| `assets` | `Assets` | instant | debit |
| `equity` | `Equity` | instant | credit |
| `liabilities` | `Liabilities` | instant | credit |
| `cash_and_cash_equivalents` | `CashAndCashEquivalents` | instant | debit |

Element names are broken by typesetting whitespace in the source HTML, so whitespace is
stripped before matching. Matching is on **namespace family plus local name**, never on
the literal string `ifrs-full:Revenue`: the prefix is report-local and the namespace
carries a taxonomy date that varies by filing year. `ifrs-full:AssetsTotal` does not
exist; a search of the whole consolidated Annex VI text for `AssetsTotal` and
`TotalAssets` returns zero hits. It had entered this project's planning once as a
hallucination, which is why the resolution step exists at all.

Three related elements exist and are **not** substituted:
`RevenueFromContractsWithCustomers`, `EquityAndLiabilities`, and
`CashAndCashEquivalentsIfDifferentFromStatementOfFinancialPosition`.

No sign flip is applied. The xBRL-JSON value is the signed fact value; Inline XBRL
`sign` and negated presentation labels are display concerns already resolved in the fact
model. A loss appears as a negative `ProfitLoss` and that is correct. There is no scale
aspect in the OIM, so `fact_pilot.scale` is retained for schema stability and is always
NULL.

## 7. Gates

| Gate | Assertion | Threshold | Verdict |
| --- | --- | --- | --- |
| G1 | standard-tag coverage, n=20 pilot | ≥ 90% | PASS, 93.3% |
| G2 | no XBRL metadata survives redaction | 0 failures | PASS, 20 documents |
| G3 | required corpus ≤ available corpus | — | **VOID** |
| G5 | frame integrity | VOID above 10% failure | PASS, 0.7% |
| G6 | exclusion rate | ≤ 25% | PASS, 2.3% |
| G7 | no document content in any request | 0 failures | PASS, 789 rows |

G3 is VOID rather than FAIL because its inputs — p̂_d and ρ̂ — were never measured. FAIL
would assert that the corpus was too small, which was never established. `precommit.ps1`
fails if `reports/G3.md` ever records PASS or FAIL, since that would mean a pilot ran and
`EVAL.md` §10 needs a new amendment first.

G2 and G7 are leakage assertions on documents sent to models. **Neither says anything
about Arm A**, which makes no model calls; no document leaves the machine, so the
assertion is inapplicable rather than passing. G7's verdict line states the scope of its
own strongest clause: clause 3 covers 155 rows and 20 pilot issuers, 14% of the total.

## 8. Citation status

Mirrored from `reports/G3.md` §6, which is authoritative.

| Citation | Status |
| --- | --- |
| Cameron, Gelbach & Miller | **Verified** from the supplied PDF: NBER Technical Working Paper 344, September 2007, "Bootstrap-Based Improvements for Inference with Clustered Errors". The 2008 *REStat* 90(3) 414–427 published form is [unverified]. |
| Pustejovsky & Tipton | **Verified**: arXiv:1601.01981v2 [stat.ME], 6 Nov 2022. The abstract states that CRVE is biased downward with few clusters, giving over-rejection — direct support for `EVAL.md` §5.5. Journal version [unverified]. |
| Dietterich | **Partially verified**: the supplied file is the author preprint dated 1997-12-30. Title and author confirmed; it carries no journal, volume, pages or 1998 date. *Neural Computation* 10(7), 1998 remains [unverified]. |
| Connor (1987) | **Not supplied, not verifiable.** It is the source of the sample-size expression implemented in `src/power.py`, which follows the formula as rendered in the project plan and nothing else. |

One consequence of the last row is recorded rather than smoothed over: `src/power.py`
reproduces 17 of 18 issuer cells and 5 of 6 pair counts of the planned power table
exactly, and disagrees on one — 186 against a tabulated 187. All three derived issuer
counts are identical either way, so no decision turned on it. `tests/test_power.py`
asserts 186 and carries the falsifier: if a copy of Connor shows a continuity correction
yielding 187, the test is wrong and the table is right.

## 9. Arm B, in brief

Estimand: the rate at which a model reproduces a gold figure given only the issuer name
and fiscal year. Unit: (provider, issuer, call, field). Cluster: issuer. Interval: a
nested bootstrap — resample issuers with replacement, then draw one call per resampled
issuer — B = 10,000, seed 20260829, α = 0.05. The nesting is necessary because the
process is not deterministic at temperature 0: repeat calls under an identical prompt
hash disagreed on 25.3% of Gemini issuers and 42.9% of DeepSeek issuers, so an
issuer-only cluster bootstrap would understate. Primary endpoint reported per field, not
only pooled, because the exact-match tolerance spans EUR 0.005 to EUR 500,000 across the
frame. Full plan: `EVAL.md` §12. Results: `reports/CLOSED_BOOK.md`.

## 10. Numeric provenance

No number in `README.md` or in this file was typed from memory. Each is reproduced from
`reports/*.md` or `DEVLOG.md`, and stage 10 of `scripts/precommit.ps1` fails the commit
if a numeric string in either file cannot be found in that corpus. Fenced code blocks and
inline code spans are excluded from that check: they carry commands, file paths and
identifiers, not claims.


