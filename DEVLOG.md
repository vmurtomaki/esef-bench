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

### Milestone 7 — The gate as specified could not pass

Phase 2's §7 defined G2 as: for each of the six gold concept local names, a
case-insensitive search over the redacted document's full byte stream returns zero
matches. Measured on the XBRL International example fixture, after deleting `ix:header`
entirely, the remaining *displayed* text yields 5 matches for `Assets` ("Non-current
assets", "Total current assets", "Total assets"), 6 for `Equity`, and 2 for `Liabilit*`.
Four of the six names — `Revenue`, `Assets`, `Equity`, `Liabilities` — are the IAS 1
line labels; `ProfitLoss` and `CashAndCashEquivalents` are camel-case compounds and do
not collide. Deleting the labels removes the only cue the model has for locating a row,
which contradicts the same section's rule that metadata is stripped and content is not.

`EVAL.md` §4.2 had already been rewritten pre-freeze to assert on the machine-readable
channel (Milestone 3), so the frozen pre-registration and the phase prompt disagreed.
The pre-registration won. §4.2 names channels but not a byte-level object, so the
implementation splits into two assertions, recorded in §10 before any corpus run:

- **G2a** — whole byte stream, case-insensitive, for tokens that cannot occur in prose.
- **G2b** — the six local names over a *machine-readable projection*: element names,
  attribute names, attribute values, comments, PIs, the `<head>` subtree and `<style>`
  bodies, excluding `<body>` text. Strictly broader than §4.2's wording, since it also
  covers `@class` and `@style`.

### Milestone 8 — Three false positives, each a different channel

G2 failed on 2 of 20 on the first corpus run, plus 8 documents failing a supporting test.
None was a leak.

| Document | Hit | Cause |
| --- | --- | --- |
| 8 filings | `ix_id` = `'f-8'`, `'Tag1'` | 3–4 char fact ids colliding with arbitrary bytes; `'f-8'` sits inside `encoding='utf-8'`. §7's test 7 asserts no *concept string* survives; `ix_id` is not one. |
| YIT | `Assets` ×3 | `href="https://www.yitgroup.com/siteassets/..."` — `siteassets` contains `assets`. |
| KONE | `Equity` ×1 | 1.24 MB `src="data:image/png;base64,…"` attribute. Base64 collides with 6-letter names by chance. |

The base64 and `@href` exclusions went into §10 as separate amendments with the
distinction stated: dropping base64 removes bytes that carry no semantic content in any
encoding, while excluding `@href` narrows what the gate inspects and leaves a named blind
spot (`href="#ifrs-full_Revenue"` would not trigger G2b).

### Milestone 9 — A one-line edit that disabled the entire redactor

The G2a token list contained a markdown-linkified URL — an editor had rewritten
`www.xbrl.org/2013/inlineXBRL` as `[text](url)`, so that token matched nothing. Fixing
it by `-replace '"[^"]*www\.xbrl\.org/2013/inlineXBRL[^"]*"'` against the whole file
also matched `IX_NS = "http://www.xbrl.org/2013/inlineXBRL"`, three lines away,
truncating it to the bare domain. `is_ix()` then compared every element tag against the
wrong namespace, returned False for all of them, and `strip()` ran to completion doing
nothing. 20 redacted files were written with every `ix:` element, `@name`, `@contextRef`
and `@scale` intact.

`uv run mypy --strict` reported success throughout — a wrong string literal is still a
valid `str`. The only signal was G2b reporting 224 `Revenue` hits in KONE.

**Diagnosis by inference failed three times.** First hypothesis: the quadratic
`-esef-ix-hidden` regex. Second: a base64 run in `<style>` text — falsified because the
reported offset did not move by a single byte after patching, proving the substitution
never fired. Third: the regex had deleted `strip()` — falsified by grepping `^def `,
which showed all 19 functions present. What settled it was printing the projection bytes
around the failing offset together with the preceding line, which named the containing
part (`src`, then later the truncated `IX_NS`). Every wrong guess reasoned about what
the edit *should* have done; the right answer came from reading what the code *produced*.

### Milestone 10 — Verification that cannot verify itself

`verify_phase1.ps1` ran `pilot_coverage` and `redact` — which write `G1.md` and `G2.md` —
then read those files back and asserted PASS. A check that produces its own input cannot
detect drift. It also silently regenerated `reports/G1.md` with
`SCHEMA.md commit: UNKNOWN`, destroying the provenance link that `SCHEMA.md` explicitly
instructs be recorded, and deleting the hand-written Observations section.

Replaced by `scripts/precommit.ps1`, which is read-only with respect to reports and puts
the cheap structural guards first: `IX_NS` length, no markdown link syntax in any tracked
source, and the frozen `EVAL.md` parent sha present. Those three run in under a second,
so a corrupted constant fails immediately instead of eight minutes into pytest.

Test time went 7:50 → 3:24 by caching `redact()` per path: seven parametrised test
functions × 20 documents was 140 calls for 20 distinct results.

### G2 result

PASS on 20/20. `data/nidmap.sqlite` holds 565,777 nids across 20 issuers; all 112 gold
facts join to a nid row with a matching concept. `data/nidmap.sqlite` and
`data/redacted/*.xhtml` are git-ignored — large and fully regenerable by
`uv run python -m src.redact`. Isolation of ground-truth concepts from the model is
enforced by `test_nidmap_not_in_output`, not by the ignore rules.

### What this phase adds to the takeaways

- Milestone 5's lesson was about **state**. This phase's is about **inference**: the
  `IX_NS` bug survived three confident wrong diagnoses and was found only by reading
  bytes. A hypothesis about a text edit is worth less than one `Select-String` against
  the file.
- A string can be corrupted in transit repeatedly and invisibly. The token was mangled in
  ten consecutive attempts across `redact.py`, `EVAL.md` and PowerShell one-liners,
  including inside commands written to fix it. What finally worked was checking
  `.Length` and `-match '\]\(http'` rather than eyeballing the string, because those
  survive a copy-paste that the string itself does not.
- `mypy --strict` passing says nothing about whether a constant holds the right value.
  Guards that assert on *values* — `len(IX_NS) == 35` — belong next to the type checks.

## Phase 3 — Power, cost, and a horizon change

Phase 3 was supposed to produce an extractor, a pilot, p̂_d, ρ̂, and a corpus size. It
produced the statistics layer, four measurements, and a decision not to run the pilot.
`src/extract.py` was never written. That is the phase's actual output and this section is
the argument for it.

### Milestone 11 — The statistics layer, and one wrong cell in the plan

`src/power.py`, `src/normalise.py`, `src/pilot_stats.py` and `src/score.py` were written
first because every one of them is fully determined by frozen text and needs no API
access. 37 tests, `mypy --strict` clean.

`test_power_reproduces_published_table` did its job on the first run. `PLAN.md` §2.5 has
18 issuer cells and 6 pair counts; 17 and 5 reproduce exactly. The exception:

| δ | p_d | formula | table |
| --- | --- | --- | --- |
| 0.05 | 0.06 | 185.9977 → **186** | 187 |

Not worth much on its own — all three derived issuer counts are 47/62/78 either way — but
it took a written test to find, and the test now carries the falsifier rather than the
conclusion. **Connor (1987) was never supplied**, so the implementation follows the
expression as rendered in the plan and nothing else. If a copy shows a continuity
correction, the test is wrong and the table is right.

Recovering the table's rounding took a second pass. `ceil` for pairs, `floor(x + 0.5)` for
issuers. Python's `round()` fails on 362.5 → 363 under banker's rounding, which is exactly
the kind of thing that looks like a formula error and isn't.

Two guards went in that the plan does not ask for:

- **`delta > p_d` raises.** In a paired 2×2, δ = p01 − p10 and p_d = p01 + p10, so
  |δ| ≤ p_d identically. The published expression still returns a finite number when
  δ > p_d, because only δ² enters under the radical. §2.5's falsifier watches the high end
  (p̂_d > 0.20 ⇒ comparing noise); the low end kills the design just as dead and silently.
- **ρ̂ is clamped at 0 before it enters DEFF.** A negative ANOVA ICC is a sampling
  artifact. Passing it through gives DEFF < 1 and a required corpus *smaller* than the
  i.i.d. requirement. The raw estimate is reported; only the power input is clamped.

Also: `m = 6` is wrong for this corpus. G1 gave 112 gold cells over 20 issuers, so the
realised mean is 5.6, and `issuers_required = n·DEFF/6` uses 6 in both the DEFF cluster
size and the pairs-to-issuers divisor. At ρ=0.2 the correct m̄ costs 2.9% more issuers.
`power.py` takes `m` as a parameter; the default is 6 only so the published table
reproduces.

### Milestone 12 — Four measurements, in the order that mattered

No API key existed, so `scripts/dryrun.py` was written to exercise the whole chain
offline: real gold from `corpus.sqlite`, fabricated answers with a known clustered
discordance process, into a scratch database that is never `data/responses.sqlite`. It
asserts the scorer recovers the injected p̂_d to 1e-9 and that the abstention and
parse-error paths both fire. It also prints the reduction survival fraction, which is how
the number below got measured at all — a side effect of the smoke test, not a separate
step.

**1. The model slugs are real.** `deepseek/deepseek-v4-flash-0731` (1,310,720 tokens) and
`openai/gpt-5.6-luna` (1,050,000). Both were treated as unverifiable until the
`/api/v1/models` endpoint said otherwise, which was correct procedure and cost one command.

**2. The documents are enormous.** 513.6 MB across 20 files. Mean 25.7 MB, max 81.6 MB.
The nid spans are innocent: 565,777 × ~33 B ≈ 0.93 MB/document, 3.6% of the mean.

**3. Reduction is not enough.** Stripping `<head>`, `<style>`, `<script>` and base64 runs
leaves survival 0.1815 — 4.66 MB/document, **~1.33 M tokens, above `gpt-5.6-luna`'s
window.** Max ~2.5 M, above both. One document, one call is not executable. Projected cost
at that size: $51.66 for FI, $435.81 for Nordic.

**4. Real tables survive, so a projection would have worked.** An element and attribute
census found 3,850 `table`, 34,329 `tr`, 142,728 `td` — the pdf2htmlEX positioned-`div`
nightmare did not materialise. `class` (1,003,402) and `style` (399,616) are 1.40 M
attributes carrying nothing once real table structure exists. Estimated post-projection
~280 k tokens/document, $10.91 for FI.

### Milestone 13 — A measurement command that lied, and how it was caught

The census command also printed a "text-only" figure of 127.3 MB, computed with
`itertext()` on the raw tree. `itertext()` walks `<style>` and `<head>`, so it counted CSS
as prose. **The tell was that it exceeded the 93.2 MB post-reduction total** — a subset
cannot be larger than its superset. Caught by comparing two numbers produced ten minutes
apart, not by reading the code.

Same shape as Milestone 9's `IX_NS` bug and worth stating as a rule: *a measurement is not
trustworthy because the code that produced it looks right. It is trustworthy when it is
consistent with another measurement taken a different way.* Every number in `reports/G3.md`
that mattered — survival fraction, token counts, attribute counts — has a second number it
has to agree with.

### Milestone 14 — Horizon change: A-vs-B is dropped

The projection layer would have fixed the cost and the context window. It was declined,
and the reasoning is in `reports/G3.md` §3. The short form:

1. It changes the estimand. Frozen §1 says XHTML. A whitespace-collapsed text projection
   is a different task, and this would have been the second scope amendment made in
   response to a cost number.
2. **It hollows out G2 while leaving it reporting PASS.** G2b inspects element names,
   attribute names, attribute values, `<head>` and `<style>`. A text projection has none of
   those. G2b goes near-vacuous; only G2a survives. A reader seeing "G2 PASS 20/20" before
   and after would conclude the redactor was doing equivalent work in both regimes. It
   would not be. A vacuous assertion reporting PASS is worse than no assertion, because it
   looks like evidence.
3. Even at projection prices, Δ=0.03 needs 130–544 issuers, which needs Nordic or EU-27 —
   and `CORPUS_SCOPE.md` already flags that expanding there breaks the shared-language
   cluster property §5.2 uses to justify clustering on the issuer at all.

What replaces it, per the `EVAL.md` amendment of 2026-08-27:

- **Arm A (primary, zero API cost):** ESEF standard-tag coverage over FI (149) or Nordic
  (1257) rather than the 20-issuer pilot. G1 at scale. The six fields, the context
  selection rules and the exclusion codes are all unchanged and already implemented.
- **Arm B (secondary, ~$5):** the closed-book contamination probe already written into
  §4.3–4.4, one model family, 30–50 issuers. G4's 5% threshold becomes its endpoint.

The finding was already in hand and had been since Milestone 5. **93.3% standard-tag
coverage means 6.7% of a mandated machine-readable disclosure regime is not machine-readable
for six IAS 1 aggregates**; 4 of 20 large Finnish issuers omit the revenue aggregate and 3
of 20 omit total liabilities, the latter verified against KONE's own xBRL-JSON. That is an
ESEF data-quality result. It needs no model, no key, no power calculation, and it does not
expire when the next model ships.

### What is kept, deliberately unused

`src/power.py`, `src/pilot_stats.py`, `src/score.py` and `src/normalise.py` stay in the
tree, tested and type-clean, and **nothing in this repository invokes them on real data**.
They are the design that was specified and then declined, and `reports/G3.md` is the record
of why. The non-inferiority construction — pass iff the lower 95% bound on (acc_B − acc_A)
exceeds −Δ, so that under-powering *fails* the build instead of passing it — is the
strongest methodological content the project produced, and deleting it to tidy the repo
would delete the best thing in it. A pre-registration that stops a project is a better
artifact than one that rationalises it.

### What this phase adds to the takeaways

- Milestone 5 was about state. Milestone 9 was about inference. This one is about
  **cross-checking**: the only bug found in Phase 3 was found by two numbers disagreeing,
  and the only thing that stopped an unaffordable pilot was measuring the corpus before
  writing the client for it.
- **The blocking instruction was right and it paid.** "Do not write the extractor against a
  remembered model identifier" cost one command to satisfy. Refusing to write
  `src/extract.py` until the documents had been measured is what surfaced the 1.33 M-token
  problem *before* a budget existed to waste on it.
- G3 is **VOID, not FAIL**. p̂_d and ρ̂ were never measured, so the gate had no inputs. The
  distinction matters: FAIL would mean the corpus was too small, which was never
  established.

## Phase 4 — Arm A at frame scale

148 FI issuers drawn, 147 indexed, 882 cells. **Pooled standard-tag coverage 93.9%, 95%
cluster-bootstrap CI 91.8–95.7% over 147 issuer clusters.** The pilot's 93.3% sits inside
the interval: n=20 was not a small-sample artifact. G5 PASS, G6 PASS at a 2.3% exclusion
rate.

### Milestone 15 — Three interface assumptions that only break at scale

All three were invisible at n=20 and each was found by reading the `xbrl-filings-api` 1.0
sdist rather than by running against 148 issuers and interpreting the wreckage.

- **`download(files=["json"])` does not raise on a missing file.**
  `download_specs_construct._get_filing_download_specs` logs a warning and returns `None`
  when `json_url` is falsy; `download()` then completes normally with
  `json_download_path` still `None`. Without a guard the row indexes the *string*
  `"None"` as a path and fails later, in the classifier, far from the cause. One issuer
  hit this: `7437004UOFZRIUWTUG97`, filing `...-2023-12-31-ESEF-FI-0`, no JSON conversion.
  1 of 148 = 0.7%, well under G5's 10% VOID threshold.
- **`get_filings` does not truncate.** `limit` defaults to `NO_LIMIT = 0` and
  `options.max_page_size = 200`, so a 170-result country query pages internally. Had the
  default been 100, the frame would have been silently short and every downstream count
  wrong but self-consistent — the worst failure shape there is.
- **json-only fetch changes what `filing.sha256` means.** No package bytes exist to hash,
  and `check_corruption` only ever consults `package_sha256`, so the stored hash is the
  JSON file's and nothing is verified against the server. Recorded in §11.11 rather than
  left to be inferred from the code.

### Milestone 16 — A gate that contradicted itself

§7 required `COUNT(*) FROM filing == 148` exactly *and* tolerated up to 10% fetch
failures. The two cannot both hold: one failure breaks the equality. Resolved before the
run by splitting the frame into three recorded sets — drawn (`frame`), failed
(`fetch_failure`), indexed (`filing`) — and restating the assertion as
`|I| + |X| = |F|` with disjointness. The denominator is 6·|I|, which makes the rate
**conditional on fetchability**; that conditioning is in COVERAGE.md's headline, not a
footnote, and every failure is published by LEI so it can be audited rather than assumed
ignorable.

Same shape as Milestone 5's lesson about state: the assertion that would have fired here
was one a human had to notice, and it was noticed by reading the two rules next to each
other, not by running anything.

### Milestone 17 — Purge-before-insert silently disarmed the content-hash pin

§3.1 pins each filing by SHA-256. The pin lived in `filing.sha256`; Arm A's
`purge_frame` empties `filing`; `assert_pinned_hash` then finds no row and returns
successfully. The pin would have been vacuous across exactly the re-runs it exists to
protect — passing, not failing. Pins moved to a `pin` table keyed (lei, filing_index)
that the purge does not touch, with `test_pin_survives_purge` as the assertion.

A *different* `filing_index` — a newly published year — is deliberately not a violation;
it is indexed and shows up as a changed `fy_end`.

### Milestone 18 — The freeze commit survived only because the reports embedded its sha

After the frame ran, three successive `git reset --hard HEAD~1` left `master` at the
Phase 3 commit and the Phase 4 freeze unreachable from any branch. `EVAL.md` §11 claims,
as its load-bearing and deliberately checkable property, that it was frozen before any
coverage number existed. With the commit orphaned, that claim looked unverifiable and the
phase's own rule — "any amendment made after a coverage number is computed is worthless" —
appeared to apply.

What rescued it was that `coverage_stats.py` writes the `$evalSha` it was invoked with
into the header of all three reports. `6b11d3b6c0e9addb3b0a2b7ae139334990ea193d` was still
in the reflog, `git cat-file -t` confirmed it was a commit, and `git diff --stat` against
it showed the working tree's `EVAL.md` byte-identical. Recovery was `git branch
freeze-11 <sha>` and a fast-forward: no new sha, the citation in the reports still
resolves.

**Learned:** an artifact that records the identity of the thing that authorised it can
survive the loss of that thing's normal index. Milestone 3's problem was the reverse — a
tree sha written into its own tree cannot be self-consistent — and the resolution is the
same principle from the other side: the pointer has to live in something outside what it
points at, in *both* directions.

### The premise behind clustering is not supported, and that is fine

**ρ̂ = 0.1099**, not the near-unity §5.2 assumed from shared layout templates and tagging
vendors. Coverage is mostly a field-level property: `revenue` and `liabilities` carry
almost all the failures, across issuers, rather than whole issuers tagging badly. Hiab and
Outokumpu failing both fields at n=20 was suggestive of vendor clustering and, at n=147,
does not generalise.

Clustering on the issuer remains correct — the CI is ~1.24× the i.i.d. width
(DEFF = 1 + 5·0.11 = 1.55), and `test_cluster_bootstrap_widens_under_clustering` is what
proves the resampling is over issuers and not cells. But §9's third falsifier does not
fire, and the declined A-vs-B design's central worry, that ρ̂ → 1 would make any corpus
useless, was unfounded for *this* estimand. It says nothing about the discordance
indicator, which was never measured.

### What this phase adds to the takeaways

- Milestone 5 was state, 9 was inference, 14 was cross-checking. This one is
  **reading the dependency instead of the README**: all three scale-only interface bugs
  came out of the sdist in one session, before a single one of them could produce a
  confusing failure at n=148.
- The most valuable line in the whole phase is the sha in a report header, written for
  provenance and cashed in as disaster recovery.

## Phase 5 — Arm B, the closed-book contamination probe

294 calls plus a 147-issuer replay, $0.30, G7 PASS over 789 request bodies.
**Gemini: 0.5% exact match, 43.6% of cells within 10% of gold. DeepSeek: 0.0%
and 17.0%.** The pre-registered exact-match endpoint reports near-zero for both
models while one of them reproduces two-fifths of a European issuer's balance
sheet to within a tenth. That gap is the finding, and the secondary that
revealed it was pre-registered in §12.5 before the first call precisely because
the @decimals tolerance was expected to be too fine.

### Milestone 19 — Five blockers, four resolved by reading vendor docs

The phase opened blocked on six items. One (prominence stratification) was
supplied; four resolved from vendor documentation in one session; one — the
prompt text and field keys — only the user had. The pattern from Milestone 1
repeated: "ask for the spec" was right in spirit, but reading the vendor's own
reference is strictly better than asking someone to paste it.

Two recollections were wrong in ways that mattered. `deepseek-v4-flash-0731` is
a *model version* label, not an API model string, and would have 400'd every
call. `thinkingBudget: 0` does not disable thinking on Gemini 3 Flash — the
documentation states full thinking-off is unsupported and `low` is the floor.

### Milestone 20 — A config probe that proved the wrong thing

The 2026-08-28 probe returned zero reasoning tokens and I froze `thinkingBudget:
0` into §12.2 on that basis. The probe's prompt was `Return the JSON object
{"ok": true}`. Dynamic thinking spends nothing on a trivial task, so the probe
established that the model *can* not think, not that it *would not* on the real
prompt. The `--limit 10` smoke run raised ReasoningNotDisabledError on call ~5.

The guard existed because §12.2 pinned reasoning to zero and I wanted the pin
asserted rather than assumed. It caught a defect in the pin itself.

**Learned:** a probe is only evidence about inputs of the same difficulty as the
ones it stands in for.

### Milestone 21 — Replay killed three claims I had already written down

The strongest-looking early results were single-call artifacts. All three died
to a second call:

| Claim, from one call | After replay |
| --- | --- |
| Gemini recalls Ahlstrom-Munksjö revenue exactly | 4 calls: 0.00%, 13.1%, 2.35%, 2.46% error; profit_loss went 0.53%, 112%, 0.95%, 218% |
| DeepSeek abstains on post-cutoff corporate entities (Hiab, Kalmar, Anora) | 15.7% abstain-flip on FY2025; the pattern is substantially noise |
| Both models abstain on the same issuers | They do not; only Gemini's abstention is stable |

Measured disagreement at temperature 0, identical (provider, model, prompt_sha,
lei): **Gemini 37/146 (25.3%), DeepSeek 63/147 (42.9%)**. Decomposed, the number
splits four ways rather than one:

| | n | abstain-flip | value-differs | always-abstained |
| --- | --- | --- | --- | --- |
| gemini FY2025+ | 107 | 0.0% | 0.0% | 107 |
| gemini pre-FY2025 | 39 | 2.6% | 94.9% | 1 |
| deepseek FY2025+ | 108 | 15.7% | 39.8% | 18 |
| deepseek pre-FY2025 | 39 | 2.6% | 48.7% | 3 |

Format-only disagreement is 1 cell in 293. Everything else is a substantively
different number.

Gemini's FY2025 column is the one result the replay *strengthened*: 107 of 107
issuers, 214 calls, zero variation. A step function at the training boundary,
with Componenta Oyj (FY2024) the most recent filing it will answer.

### Milestone 22 — Arm B found three defects in Arm A's corpus

None was detectable by Arm A, because Arm A never used `filing.name` or
`filing.fy_end` as anything but a label.

- **Digitalist Group, `fy_end = 2031-01-01`.** Three facts in the filing itself
  carry a period ending 2031-01-02, so `last_end_date` reported it faithfully;
  the true end is 2022-12-31. All 5 EXCL_PERIOD_MISSING cells in COVERAGE.md are
  this one issuer. Arm A was **not** re-run: the correction moves coverage from
  93.9% to ~94.4%, inside the published interval, and re-drawing a frame after a
  number is visible is Milestone 5 Problem 1.
- **Three LEIs whose registry name is a different organisation than the filer.**
  Business Entity Data B.V. carries Fortum's FY2020 report; Patentti- ja
  Rekisterihallitus carries Wulff's; a German publishing KG carries Anora's. In
  all three the filing's `entity` aspect matches its own LEI, so the filing is
  correctly attributed and GLEIF's name is wrong. Consequence for Arm A: Fortum,
  Wulff and Anora each appear twice in the 148-issuer frame.
- **A taxonomy-host heuristic flagged 50 issuers and 45 were benign.** The
  heuristic found the cases; it could not be the criterion. The criterion is the
  confirmed identity mismatch, and the list is closed at three.

### Milestone 23 — The billing check that §7 mandates, and what it found

| | Console | response_cache | Δ |
| --- | --- | --- | --- |
| Gemini requests | 479 | 455 | +24 |
| Gemini 503s | 117 | 107 | +10 |
| DeepSeek requests | 337 | 334 | +3 |
| DeepSeek cost | $0.02 | $0.0311 recorded / $0.0260 cache-aware | — |

**24 Gemini requests reached Google and were never persisted** — 5% of that
provider's traffic, the exact failure mode §7 names. And `cost_usd` overstates
DeepSeek by ~20% because it charges all input at the cache-miss rate; 24,192 of
72,426 input tokens were prefix-cache hits at a rate 31× lower, which is
expected when 147 prompts share an identical 800-byte template prefix.

Neither is load-bearing. Both are invisible without the check.

### What this phase adds to the takeaways

Milestone 5 was **state**, 9 was **inference**, 14 was **cross-checking**, Phase
4 was **reading the dependency**. This phase is **replay**.

Every substantive claim I made from a single model call was wrong, and each one
survived scrutiny at the time — the euro-exact revenue match looked like
verbatim recall, and the abstention pattern looked mechanistic. Both died to one
repeat call. The generalisation past this project: a closed-book benchmark that
reports single-call accuracy is reporting a draw, not a rate, and the practice
of reporting it is near-universal.

The second-order point is that §12.5 pre-registered the replay *and* the
relative-error secondary before any call, on the argument that the @decimals
tolerance was finer than the process. Both were written as hedges. Both turned
out to carry the finding.

### The five lessons are one lesson at five scales

Read as a sequence, the takeaways from Milestones 5, 9, 14, Phase 4 and Phase 5
look like five separate hazards: stale state, wrong inference, uncrosschecked
measurement, an unread dependency, an unreplayed call. They are the same hazard.

In every case a claim looked supported and was not, and in every case the thing
that settled it was **an independent second observation** — never more reasoning
about the first one.

| Phase | The claim that looked fine | What settled it |
| --- | --- | --- |
| M5 | "G1 passed at 92.5%" | reading `COUNT(*) FROM filing` and finding 21 |
| M9 | three confident diagnoses of the redactor bug | printing the bytes at the failing offset |
| M13/14 | a 127.3 MB "text-only" measurement | a second measurement it contradicted |
| Phase 4 | the library README's description of `country` | the sdist's own source |
| Phase 5 | a euro-exact revenue recall | calling the same prompt again |

The corollary is uncomfortable and worth stating plainly: every one of those
wrong claims survived scrutiny at the time it was made. Care is not the control.
A second observation, taken by a different route, is the control — and the design
should budget for one wherever a number is load-bearing, rather than reaching for
one only after something looks wrong.

That is also the argument for what this repository spends most of its lines on.
`test_cluster_bootstrap_widens_under_clustering` exists so the resampling cannot
silently resample the wrong unit. `test_power_reproduces_published_table` carries
a falsifier rather than a conclusion. G2 splits into a byte-stream assertion and
a projection assertion because one of them alone could pass vacuously. G7 states
the 14% scope of its own strongest clause in the verdict line. None of these
found a bug the day it was written. Each is a second route to a number that would
otherwise rest on one.

## Phase 6 — Write-up, and a guard that was wrong three times

`README.md` and `METHODS.md`, plus `precommit.ps1` stage 10: every numeric string
in both documents must appear verbatim in `reports/*.md` or in this file. Milestone
5, Problem 4 is the reason it exists — a fabricated "91.6% (110/120)" nearly
shipped and was caught only because the generated tables above it disagreed.

### Milestone 24 — Four claims in the old README that did not trace

Removed or corrected before the stage was written, by reading rather than by
grepping:

- **"225 tests"** appeared in no report and no script. It is true — pytest prints
  it — but nothing generated carries it, so it is out. The stage would have caught
  this one.
- **"no reported result invokes them on real data"**, said of `src/power.py`,
  `src/pilot_stats.py`, `src/score.py` and `src/normalise.py`, was false for two of
  the four. `coverage_stats.py` imports `icc_oneway` and it produces the ρ̂ in
  `COVERAGE.md`; `closed_book.py` imports `value_correct` and it produces every
  exact-match figure in `CLOSED_BOOK.md`. Only `power.py` is wholly uninvoked. The
  repository map now states the status per file. A block claim was easier to write
  and was wrong about half its subjects.
- **"~76%"** for DeepSeek's post-cutoff answer rate was in no report. Replaced by
  the reported abstention rate, 24.3%.
- **"€0.005"** where `CLOSED_BOOK.md` writes `EUR 0.005`. Verbatim matching does not
  care what the reader prefers.

Two of these four are the kind a string check finds. Two are not: a false claim
about which modules are dead code contains no numbers at all. The stage is a floor,
not a ceiling, and the map entry for `pilot_stats.py` is deliberately awkward —
"PARTLY DECLINED", split by function — because the tidy version was the false one.

### Milestone 25 — The stage failed open, twice, before it worked

First run flagged six tokens. Five were not claims: `256` from "SHA-256", `97.5`
from a percentile pair, and three section references (`11`, `12.3`, `9.1`). The
sixth was `120`, from "(112 of 120, 93.3%)" — and `120` is in `reports/G1.md` and
in this file half a dozen times, so the guard was accusing the corpus of not
containing something it plainly contained.

Two candidate causes: the corpus was not being assembled, or the token was not
being extracted as written. The discriminating observation was three lines —
print `$corpus.Length`, the file count, and `.Contains('120')` — and it returned
65,403 / 9 / True. Corpus fine; extraction wrong. `\d[\d,]*` is happy to end on a
comma, so the token was `120,`, which is absent from every report by construction.

The fix anchored the separator to three digits, `\d{1,3}(?:,\d{3})*`, and
introduced a worse bug in the same line: that pattern cannot match an unseparated
run longer than three digits, so the bootstrap seed `20260827` splits into `202`,
`608` and `27`, each of which occurs somewhere in 65 kB of reports containing
dates. It would have passed forever without ever comparing the seed to anything.
Resolved with an explicit alternation, separated form first.

### Milestone 26 — Three tripwires, because a guard that never fired is not known to fire

The stage had by then produced one false positive and zero true positives. Rather
than trust it, three fabricated figures were inserted into `METHODS.md` in turn
and the suite re-run:

| Inserted | Branch under test | Result |
| --- | --- | --- |
| `99.7%` | bare decimal | named |
| `1,234,567` | anchored separator | named |
| `88888888` | long unseparated run | named |

The third is the one that mattered: it is the case the second regex silently
broke, and it is not exercised by any real number in either document. A clean run
with all three removed confirmed the stage goes quiet on a tree it had failed.

Cost: four full suite runs at ~11.5 minutes each, because stage 10 sits behind
mypy and pytest. Milestone 10's argument — cheap structural guards first — applies
and was not acted on.

### What this phase adds to the takeaways

The same lesson at a sixth scale, and this time the thing that looked supported
and was not was **the guard itself**. `120` flagged because the check was broken,
not because the document was; the corrected check then passed on a number it was
no longer capable of examining. Both were settled the same way as everything in
the table above — an independent second observation, never more reasoning about
the first.

The uncomfortable corollary, stated in that table's own terms: a check that has
only ever passed is indistinguishable from a check that cannot fail. Three of the
guards listed at the end of Phase 5 have still never fired in anger. That is the
argument for aiming a deliberate falsifier at each of them once, which this phase
did for stage 10 and has not done for the others.

### Milestone 27: The Predicate Defect and the Limits of Testing (2026-08-30)

A scoring defect survived 225 tests, pre-commit structural guards, and manual review. `Cell.relative` overloaded `None` to mean both "gold below floor" and "no value parsed." The bootstrap dropped both, reporting accuracy conditional on answering rather than recall against the frame. 

When corrected by recomputation over the frozen response set (no model calls), the secondary endpoint inverted:
* Gemini within-10%: 43.6% → 10.0%
* DeepSeek within-10%: 17.0% → 13.9%

The 43.6% figure was generated by correct code that perfectly executed the wrong logic. It passed every automated gate. What falsified it was reading the implementation predicate against the pre-registration text (`EVAL.md` §12.5) — an independent manual verification route distinct from the test suite. The Phase 5 relative-error claims in this log are officially superseded.
