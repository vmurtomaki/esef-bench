# esef-bench

A pre-registered study of what large language models know about European
financial filings without being shown them, and of how machine-readable those
filings actually are.

Two arms, both measured over the same frame of 147 Finnish issuers drawn from
[filings.xbrl.org](https://filings.xbrl.org). Total API spend: **$0.30**.

---

## Three findings

### 1. Single-call closed-book accuracy is not a rate

Asked the same question twice at `temperature = 0`, with an identical prompt
hash and an identical issuer, the two models disagreed on:

| Model | Issuers called twice | Disagreed |
| --- | --- | --- |
| `gemini-3.7-flash` | 146 | **37 (25.3%)** |
| `deepseek-v4-flash` | 147 | **63 (42.9%)** |

Only 1 disagreement in 293 was cosmetic (`1500000.0` vs `1500000`). Every other
one was a substantively different number.

This is the most transferable result here and it is almost never reported.
Closed-book and recall benchmarks routinely publish accuracy from one call per
item. At these disagreement rates that figure is a draw from a distribution, not
an estimate of one — and the interval quoted alongside it, if it clusters only
on the item, understates.

Three claims in this project's own development log were formed from single calls,
looked mechanistically convincing, and were **falsified by one repeat call**. See
`DEVLOG.md`, Milestone 21.

### 2. The measuring instrument determined the finding

The pre-registered primary endpoint was exact value match within the filing's own
`@decimals` tolerance — as fine as €0.005 for some cells. The pre-registered
secondary was relative-error concordance. They disagree about the same model on
the same cells:

| Model | Exact match | within 1% | within 10% |
| --- | --- | --- | --- |
| `gemini-3.7-flash` | 0.5% | 14.8% | **43.6%** |
| `deepseek-v4-flash` | 0.0% | 1.8% | 17.0% |

Reporting only the primary would have concluded "no contamination." One of these
models reproduces two-fifths of a European issuer's balance sheet, from memory,
to within a tenth.

The gradient across fields replicates and points at a mechanism — Gemini reaches
83.8% within 10% on **revenue** and 10.9% on **cash and cash equivalents**.
Revenue is the figure that appears in press coverage; cash appears only inside
the statements.

### 3. A hard training-cutoff boundary, and two opposite calibrations

`gemini-3.7-flash` abstained on **107 of 107** FY2025 filings — every cell,
across 214 calls, with zero variation — and on 1 of 39 earlier ones. Componenta
Oyj (FY2024) is the most recent filing it will answer. A step function, not a
gradient.

`deepseek-v4-flash` answered ~76% of the same post-cutoff filings, at 17% within
10% — barely distinguishable from magnitude guessing, and its abstention flips
on 15.7% of issuers between identical calls.

Same task, opposite failure modes: one model refuses what it cannot know, the
other fills it in.

### Arm A, separately: 6% of a mandated disclosure regime is not machine-readable

Pooled standard-tag coverage of six IAS 1 aggregates across 147 issuers:
**93.9%** (95% cluster-bootstrap CI 91.8–95.7%). `liabilities` reaches only
79.6% — 30 of 147 issuers report no bare `ifrs-full:Liabilities`, tagging the
components without the total. That is a legitimate IAS 1 presentation and a
machine-readability gap at the same time.

---

## Method

The design is pre-registered in `EVAL.md`, frozen before results existed, and
amended in the open rather than edited. Every amendment records whether results
were visible when it was made.

- **`EVAL.md` §1–9** — frozen 2026-08-26, before any coverage number.
- **§11** — Arm A plan, frozen 2026-08-27, verifiably before the scaled run.
- **§12** — Arm B plan, frozen at commit `f6b6a6e`, before the first model call.

Gates are named, thresholded in advance, and permitted to return `VOID` rather
than being forced to a verdict:

| Gate | Question | Result |
| --- | --- | --- |
| G1 | standard-tag coverage ≥ 90% at n=20 | PASS (93.3%) |
| G2 | no XBRL metadata survives redaction | PASS, 20/20 |
| G3 | required corpus ≤ available corpus | **VOID** — inputs never measured |
| G5 | frame integrity | PASS |
| G6 | exclusion rate ≤ 25% | PASS (2.3%) |
| G7 | no document content in any request | PASS, 789/789 request bodies |

### The project that was stopped

`reports/G3.md` records a measurement that killed the study's original design. An
A-vs-B extraction comparison was specified, costed, implemented as far as the
statistics layer — and then declined, because the mean redacted filing measured
~1.33M tokens against a 1,050,000-token context window, and because the
projection layer that would have fixed it would have hollowed out G2 while
leaving it reporting PASS.

`src/power.py`, `src/pilot_stats.py`, `src/score.py` and `src/normalise.py`
remain in the tree, tested and type-clean, and **no reported result invokes them
on real data**. They are the design that was specified and then declined. A
pre-registration that stops a project is a better artifact than one that
rationalises it.

---

## Layout

```
EVAL.md              pre-registration and every amendment, append-only
SCHEMA.md            the six fields, sourced to CELEX 02019R0815-20250101 Annex VI
DEVLOG.md            what broke, why, and what the diagnosis cost
db/schema.sql        corpus DDL
src/fetcher.py       content-hash-pinned retrieval from filings.xbrl.org
src/pilot_coverage.py    cell classification and G1
src/redact.py        iXBRL -> plain XHTML, nid map, G2
src/coverage_stats.py    Arm A: COVERAGE.md, G5, G6
src/providers.py     two API adapters over urllib.request, no SDK
src/extract.py       Arm B: closed-book calls, no document bytes ever
src/closed_book.py   Arm B: G7 and CLOSED_BOOK.md
reports/             every gate verdict and finding, all generated
```

Reports are generated, never hand-edited. Nothing reads back a report it wrote.

## Running it

Requires Python 3.11+, [uv](https://docs.astral.sh/uv/), and — for Arm B only —
`GEMINI_API_KEY` and `DEEPSEEK_API_KEY`.

```powershell
uv sync
uv run python -m src.fetcher frame          # draw and index the frame
uv run python -m src.coverage_stats (git rev-parse HEAD)   # Arm A
uv run python -m src.extract --limit 5      # Arm B smoke run
uv run python -m src.extract                # Arm B, 147 issuers x 2 models
uv run python -m src.extract --replay       # second pass, for the replay measure
uv run python -m src.closed_book (git rev-parse HEAD)      # G7 + the finding
& scripts\precommit.ps1                     # full gate: 225 tests, mypy, integrity
```

`src/extract.py` refuses to run if `src/prompt_template.txt` does not match the
SHA-256 and byte length frozen in `EVAL.md` §12.3.

## Caveats that bound every number

- **The two models are not a controlled comparison.** `gemini-3.7-flash` cannot
  disable reasoning — `thinkingLevel: low` is its floor — while DeepSeek honours
  `thinking: disabled`. Differences between the columns are not attributable to
  memorisation alone.
- **Arm B does not bound extraction accuracy.** There is no extraction arm to
  bound.
- **The market-cap stratification pre-registered in §4.4 was not computed.** 107
  of 147 filings are FY2025, where Gemini abstains completely, so the trend is
  estimable only on the ~40 earlier issuers — which are also, by construction,
  the delisted ones with no current market cap. Filing year and prominence are
  confounded through delisting. Reported as not run rather than deleted.
- **Coverage is conditional on the filing being fetchable and parseable.** One of
  148 frame members is not in the denominator and is named in `reports/G5.md`.

## Three defects Arm B found in Arm A's own corpus

Neither arm could have found these alone; they surfaced only because Arm B was
the first thing to use `filing.name` and `filing.fy_end` as data rather than as
labels.

- **Digitalist Group** carries `fy_end = 2031-01-01`, faithfully derived from
  three facts in the filing itself with a period ending 2031-01-02. All five
  `EXCL_PERIOD_MISSING` cells in `COVERAGE.md` are this one issuer.
- **Three LEIs name a different organisation than the entity that filed.**
  Business Entity Data B.V. carries Fortum's FY2020 report; Patentti- ja
  Rekisterihallitus carries Wulff's; a German publishing KG carries Anora's. In
  each the filing's own `entity` aspect matches its LEI, so the filing is
  correctly attributed and the registry name is wrong — which means Fortum, Wulff
  and Anora each appear twice in a frame that counted 148 distinct issuers.
- **24 Gemini API requests reached Google and were never persisted locally**, 5%
  of that provider's traffic, found only by reconciling against the vendor
  console as the phase specification required.

## Licence and data

Filings are retrieved from filings.xbrl.org and are not redistributed here.
`data/` is gitignored and fully regenerable.