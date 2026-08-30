# CLOSED_BOOK — Arm B: what a frontier model recalls without the document

EVAL.md §12 sha: 109108899544ba9429ecc8e1e0bb44d3275ae7ba
Evaluated: 2026-08-30T21:50:06+03:00

G4 is **reported, not gated**. `EVAL.md` §8's 5% threshold was written as a
viability gate on an extraction benchmark that was declined (`reports/G3.md`),
so it appears below as the pre-registered reference line and crossing it fails
nothing.

## Headline

| Model | Exact match | Abstention | Parse error |
| --- | --- | --- | --- |
| deepseek | 0.0% (0.0%–0.0%) | 18.6% (12.2%–24.6%) | 0.0% |
| gemini | 0.5% (0.0%–1.0%) | 74.7% (67.9%–82.1%) | 1.6% |

Intervals are the nested bootstrap of §12.5: issuers resampled with
replacement, then one call drawn per resampled issuer. B=10,000,
seed=20260829, α=0.05. An issuer-only cluster bootstrap would
understate, because the process is not deterministic at temperature 0 (below).

**The exact-match rate is not evidence that these models hold no memory of
these filings.** It is the rate at which a recalled figure lands inside the
filing's own `@decimals` tolerance — as fine as EUR 0.005 for some cells. The
relative-error bands are the instrument with resolution matched to the process.

## Relative-error concordance

| Model | within 1% | within 10% |
| --- | --- | --- |
| deepseek | 1.5% (0.6%–2.5%) | 13.9% (10.1%–16.5%) |
| gemini | 3.4% (1.9%–4.5%) | 10.0% (6.0%–12.7%) |

Computed only where |gold| ≥ EUR 1,000,000; relative error
diverges as gold approaches zero and `profit_loss` sits near zero for several
issuers in this frame.

The denominator is every eligible cell, not every answered one: an abstention
or an unparseable value counts as outside the band, as it does for exact match.

## Per field

| Field | deepseek exact | deepseek ≤10% | gemini exact | gemini ≤10% |
| --- | --- | --- | --- | --- |
| revenue | 0.0% | 24.5% | 2.4% | 21.8% |
| profit_loss | 0.0% | 6.1% | 0.6% | 6.4% |
| assets | 0.0% | 13.4% | 0.0% | 8.4% |
| equity | 0.0% | 13.8% | 0.0% | 12.2% |
| liabilities | 0.0% | 15.2% | 0.0% | 9.4% |
| cash_and_cash_equivalents | 0.0% | 11.4% | 0.0% | 2.3% |

## Answer rate by fiscal year

| Year | Issuers | deepseek abstention | gemini abstention |
| --- | --- | --- | --- |
| 2020 | 1 | 0.0% | 0.0% |
| 2021 | 8 | 0.0% | 0.0% |
| 2022 | 8 | 0.0% | 0.0% |
| 2023 | 4 | 0.0% | 0.0% |
| 2024 | 14 | 6.1% | 0.0% |
| 2025 | 107 | 24.3% | 100.0% |
| 2026 | 1 | 0.0% | 100.0% |

Rows with fewer than five issuers are counts, not rates: 2020 (n=1), 2023
(n=4) and 2026 (n=1, Puuilo Oyj, fy_end 2026-01-31) each rest on too few
issuers to support a percentage. The FY2025 row carries 107 of 147 filings and
is where the year effect is measured.

## Temperature-0 replay disagreement

Every issuer was called at least twice under identical (provider, model,
prompt_sha, lei). This is a publishable number that is almost never reported.

| Model | Stratum | n | abstain-flip | value-differs | always-abstained |
| --- | --- | --- | --- | --- | --- |
| deepseek | FY2025+ | 108 | 17 (15.7%) | 43 (39.8%) | 18 |
| deepseek | pre-FY2025 | 39 | 1 (2.6%) | 19 (48.7%) | 3 |
| gemini | FY2025+ | 107 | 0 (0.0%) | 0 (0.0%) | 107 |
| gemini | pre-FY2025 | 39 | 1 (2.6%) | 37 (94.9%) | 1 |

## Exclusions and availability

| Class | Effect |
| --- | --- |
| Call-level availability, deepseek | 334/334 requests returned 200; 0 issuers with no successful call |
| Call-level availability, gemini | 333/455 requests returned 200; 0 issuers with no successful call |
| Registry-name defect | 3 issuers excluded, 18 cells per provider |
| 5299000J2N45DDNE4Y28 | registry: German publishing KG; filer: Anora Group |
| 743700OO8O2N3TQKJC81 | registry: Patentti- ja Rekisterihallitus; filer: Wulff |
| EVK05KS7XY1DEII3R011 | registry: Business Entity Data B.V.; filer: Fortum |
| Issuers contributing scored cells | 143 |

Availability is reported per call, not per issuer. One Gemini call —
`743700GB29FXC0VXF414` (SRV Yhtiöt) — exhausted its retries on 503 during the
primary pass and returned no parseable response; the replay pass succeeded for
the same issuer. An issuer-level rate would report 147/147 and erase it.

Issuers with no gold cell contribute no scored cells and are absent from the
matrix rather than scored zero: `743700AL68PUX6JMS644` (Digitalist Group) is
the only such case, all six of its cells being EXCLUDED by Arm A.

## Caveats that bound every number above

**The two models are not a controlled comparison on the reasoning axis.**
`gemini-3.7-flash` cannot disable thinking — `thinkingLevel: low` is its floor
— while DeepSeek honours `thinking: disabled`. One model reasons before
answering and the other does not, so differences in abstention and
`parse_error` between the columns are not attributable to memorisation alone.
This is `EVAL.md` §5.3's concern on the reasoning axis and it cannot be removed,
only stated.

**Two Gemini responses (1.1%) truncated because reasoning consumed the output
budget**, not because the model failed to answer: 496 and 492 reasoning tokens
against a shared 512-token cap left 12 and 13 tokens of output. The cap was
frozen before the reasoning floor was known.

**Arm B is not a bound on extraction accuracy.** There is no extraction arm to
bound (`reports/G3.md`).

## Billing reconciliation

Phase 5 §7 requires reconciling the row count against each provider's own
console after the run, because on timeout the client abandons while the
provider may already have billed. Consoles read 2026-08-29.

| Quantity | Console | `response_cache` | Δ |
| --- | --- | --- | --- |
| DeepSeek requests | 337 | 334 | +3 |
| DeepSeek tokens | 96,051 | 95,448 | +603 |
| DeepSeek cost | $0.02 | $0.0311 recorded, $0.0260 cache-aware | — |
| Gemini requests | 479 | 455 | +24 |
| Gemini 503s | 117 | 107 | +10 |
| Gemini cost | not reported | $0.2678 | unverified |

Three things this surfaces, none of which is visible without the check:

1. **Gemini's console counts 24 more requests than the database holds**, about
   5% of that provider's traffic. Those attempts reached Google and were not
   persisted. This is the §7 known failure mode confirmed rather than assumed,
   and it means the recorded Gemini spend is a floor.
2. **`cost_usd` overstates DeepSeek by ~20%** because it charges all input at
   the cache-miss rate. Of 72,426
   input tokens, 24,192 were prefix-cache hits at a rate
   31× lower — expected, since 147 prompts share an identical 800-byte template
   prefix. The cache-aware figure is shown above; the recorded column is left
   uncorrected so the defect stays visible. The residual against the console is
   unexplained and is not chased: `cost_usd` gates nothing.
3. **DeepSeek's +3 requests and +603 tokens are the three config probes**, which
   were issued before the freeze and never written to `response_cache`.

## Prominence stratification

**Not computed.** `scripts/lei_ticker.csv` carries no mapped tickers, so no
market-cap stratum exists. §12.1's trend test is pre-registered and remains
so; it is reported here as not run rather than removed.

Independently of the mapping, the trend is bounded by the frame: 107 of 147
filings are FY2025, and Gemini abstains on all of them deterministically, so
the trend is estimable only on the ~40 pre-FY2025 issuers — which are also,
by construction, the delisted ones lacking a current market cap. Filing year
and market cap are confounded through delisting.
