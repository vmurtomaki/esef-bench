# SCHEMA — the six fields

Frozen before any coverage number is computed. Commit this file, then pass its sha to
`pilot_coverage.py`; the sha is reproduced in `reports/G1.md`.

## Source of the concept strings

Commission Delegated Regulation (EU) 2019/815, consolidated text as applicable from
2025-01-01 (CELEX 02019R0815-20250101), **Annex VI** — the element table of the ESEF core
taxonomy. Resolved in-session by parsing the table rows of the consolidated HTML: each row
carries prefix, element name, item type + period type + balance, label role, label, and IFRS
reference. Element names are broken by typesetting whitespace in the HTML ("CashAndCash
Equivalents"); whitespace is stripped before matching.

Annex VI declares the prefix binding:

    ifrs-full -> https://xbrl.ifrs.org/taxonomy/2024-03-27/ifrs-full

The date segment is taxonomy-version specific. Filings for FY2020–FY2023 bind `ifrs-full` to
earlier versions (e.g. `.../2021-03-24/ifrs-full`). Matching is therefore on
**namespace-family + local name**, never on the literal string `ifrs-full:Revenue`:
`ns.startswith("https://xbrl.ifrs.org/taxonomy/") and ns.endswith("/ifrs-full")`. The `ifrs-full`
prefix itself is a report-local shorthand and is resolved through
`documentInfo.namespaces` (xBRL-JSON 1.0, §1.1.3).

`ifrs-full:AssetsTotal` does not exist. A search of the whole consolidated Annex VI text for
`AssetsTotal` and `TotalAssets` returns zero hits.

## The six fields

| Field key | Concept (local name in the ifrs-full namespace) | Item type | Period type | Balance | Annex VI reference column |
| --- | --- | --- | --- | --- | --- |
| `revenue` | `Revenue` | Monetary | duration | credit | IAS 1.82 a Disclosure, IAS 1.102/1.103 Example, IFRS 8.23 a, IFRS 8.28 a |
| `profit_loss` | `ProfitLoss` | Monetary | duration | credit | IAS 1.81A a Disclosure, IAS 1.106 d (i), IAS 7.18 b |
| `assets` | `Assets` | Monetary | instant | debit | IAS 1.55 Disclosure, IFRS 8.23, IFRS 8.28 c |
| `equity` | `Equity` | Monetary | instant | credit | IAS 1.55 Disclosure, IAS 1.78 e |
| `liabilities` | `Liabilities` | Monetary | instant | credit | IAS 1.55 Disclosure, IFRS 8.28 d |
| `cash_and_cash_equivalents` | `CashAndCashEquivalents` | Monetary | instant | debit | IAS 1.54 i Disclosure, IAS 7.45 Disclosure |

Related elements that exist and must **not** be substituted:

- `RevenueFromContractsWithCustomers` (Monetary, duration, credit; IFRS 15.113 a, IFRS 15.114).
  Presence without `Revenue` yields `EXCLUDED(EXCL_REVENUE_SUBSTITUTE_ONLY)`.
- `EquityAndLiabilities` (Monetary, instant, credit; IAS 1.55). Not a substitute for `Liabilities`.
- `CashAndCashEquivalentsIfDifferentFromStatementOfFinancialPosition` (Monetary, instant, debit;
  IAS 7.45 Common practice). Not a substitute for `CashAndCashEquivalents`.

## Sign

The balance attribute above is the taxonomy's natural balance, not a transformation. The
xBRL-JSON `value` is the signed fact value as reported; Inline XBRL `sign` and negated
presentation labels are display concerns that are already resolved in the OIM fact value.
No sign flip is applied anywhere in `pilot_coverage.py`. A loss therefore appears as a negative
`ProfitLoss`; that is correct and is not an exclusion condition.

## Scale

There is no scale aspect in the OIM. `scale` exists as an Inline XBRL transform attribute only;
xBRL-JSON values are already unscaled. The `fact_pilot.scale` column is retained for schema
stability and is always NULL. [unverified: that every filings.xbrl.org converter emits fully
unscaled values — cheapest check is the magnitude sanity check below.]

## Precision

`decimals` is an integer, negative for thousands/millions rounding; an omitted `decimals` key
means infinite precision (xBRL-JSON 1.0, §1). Duplicate resolution: keep the highest precision
fact; consistency test is `round(a, min_decimals) == round(b, min_decimals)`.

## Empirical cross-check against fixtures (run after `fetcher.py pilot`)

    uv run python -c "import json,glob;print(sorted({f['dimensions']['concept'] for p in glob.glob('data/packages/*/*.json') for f in json.load(open(p,encoding='utf-8'))['facts'].values() if 'Revenue' in f['dimensions']['concept'] or 'Assets' in f['dimensions']['concept']}))"

Expected: the local names above appear verbatim after the report's `ifrs-full` prefix. Magnitude
sanity check for the scale assumption: `Assets` for a mid-cap Finnish issuer should be 1e8–1e10,
not 1e2–1e4.
