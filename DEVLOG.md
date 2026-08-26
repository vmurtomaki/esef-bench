# Development Log

Short history of building Phase 1 of this benchmark, kept for anyone (including
future me) wondering why certain code looks the way it does.

## Milestone 1 — Resolving the six concept strings without guessing

`PLAN.md` flagged all six ESEF element names as unverified and named
`ifrs-full:AssetsTotal` as a hallucination that had already entered the project's
planning once. The spec's instruction was to stop and ask for documentation rather
than write plausible-looking code annotated "adjust as needed".

Three specifications were needed: the `xbrl-filings-api` query surface, the
xBRL-JSON fact model, and the IFRS element list. All three turned out to be
resolvable in-session rather than worth asking for:

- **Element names** — parsed the table rows of the consolidated RTS
  (CELEX 02019R0815-20250101) Annex VI directly. Each row carries prefix, element
  name, item type + period type + balance, label, and IFRS reference. Element names
  are broken by typesetting whitespace in the HTML (`"CashAndCash Equivalents"`),
  so whitespace is stripped before matching. All six exist; periods and balances are
  now sourced, not assumed. `AssetsTotal` and `TotalAssets`: zero hits in the whole
  consolidated text.
- **API signatures** — downloaded the `xbrl_filings_api-1.0` sdist and read
  `query.py`, `filing_set.py`, `constants.py`. Confirmed `get_filings(filters, *, sort,
  limit, flags, add_api_params)`, `FilingSet.pop_duplicates(languages=['en'])` returning
  the *removed* set, `FILE_STRING_CHOICE = ('json','package','xhtml')`, and
  `CorruptDownloadError` on SHA-256 mismatch.
- **xBRL-JSON** — the supplied xbrl.org tutorial gave the fact model:
  `facts.<id>.{value, decimals, dimensions{concept, entity, period, unit, ...}}`,
  prefixes resolved through `documentInfo.namespaces`.

**Learned:** the "ask for the spec" instruction was right in spirit but the actual
constraint is *don't write unverified strings* — and reading the package source or the
regulation itself is strictly better than asking someone to paste it.

**Consequence for the code:** matching is on **namespace-family + local name**, never
on the literal `"ifrs-full:Revenue"`. The `ifrs-full` prefix is report-local and the
namespace carries the taxonomy date, which varies by filing year.

## Milestone 2 — Two things the spec asked for that cannot be built

**`EXTENSION_TAG` vs `ABSENT` is not decidable.** The spec wanted four classes per
(issuer, field) and a headline extension-tag rate. But saying "this issuer
extension-tagged Revenue" requires mapping `company:NetSales` → Revenue, and the only
mechanisms are the anchoring arcrole or the presentation linkbase — both explicitly out
of scope. From xBRL-JSON alone, a missing `ifrs-full:Revenue` is just missing.

Resolved by collapsing to `NOT_STANDARD_TAG` plus a non-gating diagnostic: the count of
dimensionless monetary issuer-namespace facts in the exact current-period context, which
bounds `EXTENSION_TAG` from above without identifying it. G1's numerator is
`STANDARD_TAG` only, so the gate is unaffected either way.

**`fact_pilot.scale` can never be populated.** Scale is an Inline XBRL *transform*
attribute; there is no scale aspect in the OIM. Column kept for schema stability, always
NULL, documented in the DDL.

**Learned:** when a spec asks for a column or a class that the data model can't produce,
say so in the schema comment and the pre-registration rather than filling it with a
plausible value.

## Milestone 3 — The pre-registration, and a freeze that took four attempts

`EVAL.md` was supposed to be written and signed *before* any extraction code existed. It
wasn't — the fetcher and classifier came first. That can't be undone, so §10 records it
explicitly, with the clause that matters: no coverage number had been computed at freeze
time.

Three contradictions had to come out of the draft before freezing:

- §4.1 stripped `@id`/`@name` on `ix:` elements, which is exactly what §2.4 scores
  evidence correctness against. Fixed by explicitly preserving injected `data-nid`.
- §4.2's leakage assertion was a case-insensitive byte-stream check that no gold concept
  *local name* appears in the redacted document — for concepts called `Revenue`, `Assets`,
  `Equity`, `Liabilities`. That gate could never pass. Rewritten to assert on the
  machine-readable channel only.
- §3.3 re-separated `EXTENSION_TAG` from `ABSENT`, i.e. pre-registered a classification
  the pipeline cannot emit.

**Problem — `gpg failed to sign the data: No secret key`.** No GPG key on the machine and
no SSH key either. Switched to SSH signing (`gpg.format = ssh`), which satisfies "signed
commit" without a keyring to manage and reuses the key used for pushing. Note that
Git-for-Windows' bundled gpg and Gpg4win use different home directories, so a key made
under one is invisible to the other — another reason to prefer SSH here.

**Problem — the tree sha in the header can't be self-consistent.** Writing a tree sha into
a file that is part of that tree changes the tree. Compounded by `$tree = git rev-parse
HEAD^{tree}` silently failing in PowerShell (`{tree}` parses as a script block; git
received a base64 blob and errored), which left `$tree` empty and split the freeze across
two commits. Squashed with `git reset --soft HEAD~2` and switched to recording the
*parent* commit sha, which has no self-reference problem.

**Learned:** PowerShell needs `"HEAD^{tree}"` quoted. And an identifier written into the
artifact it identifies has to point at something outside itself.

## Milestone 4 — `country` is a filing attribute, not an entity attribute

The `xbrl-filings-api` README describes `Filing.country` as "Country of entity". The FI
issuer dump contained three Estonian companies and a German publisher, which prompted a
check:

```
uv run python -c "...filters={'entity.identifier':'5493000M6TVS2X0KWC97'}..."
EE  ...-2020-12-31-ESEF-EE-1
EE  ...-2020-12-31-ESEF-EE-0
EE  ...-2023-12-31-ESEF-EE-0
EE  ...-2024-12-31-ESEF-EE-0
FI  ...-2021-12-31-ESEF-FI-0
```

Tallinna Vesi has four EE filings and one FI filing. `country` is the submission
market/OAM, per filing.

**Live bug this exposed:** `pilot_leis` collected the LEI because *one* filing was FI, but
`select_filing` queried all filings for that LEI and took the greatest `last_end_date` —
the 2024 **EE** filing. The pilot would have fetched Estonian filings into an FI-defined
frame. Fixed by filtering to `country` inside `select_filing` and recording it in
`chosen_reason`.

**Learned:** a one-line docstring in a README is not a data model. The check cost one
command.

## Milestone 5 — Four G1 runs, three of them invalid

The gate passed on the first try and the number was wrong three times before it was right.

| Run | Reported | Why invalid |
| --- | --- | --- |
| 1 | 92.5% (111/120) | Valid at the time, but the blocklist changed afterwards |
| 2 | 92.1% (116/126) | **21 issuers** — stale row from run 1 |
| 3 | 91.7% (110/120) | Frame predated the Hypoteekkiyhdistys fix |
| 4 | **93.3% (112/120)** | Clean |

**Problem 1 — the frame moved after a result was visible.** Removing Ovaro and Investors
House from the blocklist (a defensible property-company rule) was done *after* seeing
92.5%. Ovaro's LEI sorts inside the fetched 20, so it displaced Konecranes. Nothing about
it was motivated by the number, but an audit trail can't distinguish that from one that
was — and the margin was two cells. Resolved by re-running rather than by explaining.

**Problem 2 — `INSERT OR REPLACE` doesn't delete.** `fetch_package` upserts; the re-run
never purged run 1's Konecranes row. Result: `Issuers fetched: 21 | cells: 126`, and a G1
computed on a denominator the pre-registration doesn't define. Caught by reading the
report header, not by any assertion.

**Problem 3 — the exit code was decorative.** `pilot_coverage.main` returned 0 on PASS,
FAIL *and* VOID. So `$LASTEXITCODE` = 0 after a run meant nothing. Worse, at the same time
`tests/test_pilot_coverage.py` imported a `g1_verdict` that didn't exist in
`src/pilot_coverage.py` — reviewed diffs and the committed tree had silently diverged. The
repo held a collection-time `ImportError` through an apparently-passing G1 run. Fixed by
extracting `g1_verdict` as the single definition of the gate (previously duplicated
between `g1_report` and `main`) and mapping it to exit codes 0/1/2.

**Problem 4 — a fabricated number nearly shipped.** A proposed Observations section stated
"91.6% (110/120 cells)". No such figure existed anywhere; it was derived from a
hypothetical frame and conflicted with the report's own headline in the same file. Caught
because the generated tables above it said something different.

**Learned:** the guard rails that worked were the ones that made the machine refuse.
`EmptySectorBlocklistError` stopped a contaminated frame from ever being drawn. Reading
`COUNT(*) FROM filing` before computing coverage is now a standing step. The guard rails
that failed were the ones that required a human to notice — every invalid run above
*looked* like a pass.

## Milestone 6 — Corpus scope, and what the failures actually are

`fetcher.py scope` streams every filing page once and counts distinct LEIs per country:
FI **164** raw, **149** after the sector blocklist, Nordic 1257, EU-27 2825. §0.3's
"roughly 130 issuers" estimate is now measured and was low. Note the EU-27 union counts an
issuer once per country it files in, so cross-market filers inflate it.

The eight non-standard cells at n=20 are entirely in two fields:

- **Revenue** — UPM-Kymmene, Hiab, Outokumpu and Nokia tag only
  `RevenueFromContractsWithCustomers` with no base `Revenue` total. Pre-registered as
  `EXCL_REVENUE_SUBSTITUTE_ONLY`; substitution is explicitly forbidden. Four of twenty
  large FI issuers omitting the IAS 1 aggregate is itself the finding.
- **Liabilities** — 3 of 20 report no bare `ifrs-full:Liabilities`. Verified for KONE
  against its own xBRL-JSON: `EquityAndLiabilities`, `NoncurrentLiabilities` and
  `CurrentLiabilities` are all present, the total is not. A legitimate IAS 1 presentation,
  not a tagging defect.

Hiab and Outokumpu fail *both* fields, both times by omitting the aggregate in favour of
its components. That is suggestive of the shared-tagging-vendor premise behind §5.2's
clustering justification, but n=2 is not enough to lean on.

## Phase 2 — Redactor and leakage assertion

- **G2 byte-stream assertion:** The G2b assertion (that no gold concept local name appears in the bytes) as literally specified could never pass. Four of the six concept local names are the IAS 1 line labels the model has to read, necessitating the machine-readable projection.
- **Regex `[^"]*` silent truncation:** A global `-replace` with `[^"]*` silently truncated `IX_NS`, disabling every strip step while `mypy --strict` reported success. The failure surfaced only as 224 concept hits eight minutes later during evaluation.
- **Artifact policy:** Pre-commit scripts deliberately do not call `src.redact` or `src.pilot_coverage`. A check that regenerates its own input cannot detect drift. Reports and artifacts must be rebuilt manually before running checks.

## Overall takeaways

- Every wrong number this phase came from **state**, not from logic: a stale SQLite row, a
  blocklist edited between runs, a working tree that had drifted from the reviewed diffs.
  The classifier itself was correct from first write and needed no changes after the tests
  passed.
- The two authoritative sources — the RTS text and the installed package's own source —
  answered in minutes what would otherwise have been guesses carried forward as
  `[unverified]` for the rest of the project. Reading `constraints()`-level detail is
  what separates verified from lucky.
- A pre-registration is only worth the discipline it imposes *after* results are visible.
  Three of this phase's four G1 runs were discarded for procedural reasons even though two
  of them would have passed the gate. That is the mechanism working, not friction.
- `92.5% → 93.3%` across frames with a 90% threshold means the margin is 4 cells at n=20.
  At corpus scale the rate may drift below, and the pre-registered response is §7's cut
  order (6 fields → 4), never an edit to the threshold.