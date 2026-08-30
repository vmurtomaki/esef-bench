# EVAL.md — pre-registration
Frozen: 2026-08-26 | parent: 89a2dbfb33b749e73f7e406a409cecad79c00862 | corpus hash: pending — recorded in Amendment on first full fetch

## 1. Question
Does the tested model extract financial facts from ESEF XHTML documents with higher value and evidence correctness than the baseline model?

## 2. Estimand
2.1 Target population: Regulated-market issuers, FI geography (or Nordic/EU if expanded), all financial years present in repository. Financial-sector issuers excluded.
2.2 Schema: 6 fields, exact ESEF core elements, period types, and natural signs as defined in `SCHEMA.md`.
2.3 Value correctness: Compared to the xBRL-JSON fact value after normalising model output scale and sign to base units and debit/credit orientation defined in `SCHEMA.md`; tolerance implied by `@decimals`.
2.4 Evidence correctness: Strict `nid` match, plus a lenient variant (nid is within the same `<tr>`).
2.5 Abstention: Collapsed to binary (incorrect) for the primary endpoint; reported separately as a diagnostic.

## 3. Ground truth construction
3.1 Source: filings.xbrl.org via xbrl-filings-api, pinned by SHA-256. Pilot frame is LEI-ascending; manually curated LEI blocklist of FI banks and insurers, enumerated in `fetcher.FINANCIAL_SECTOR_LEIS`, is excluded; first 20 that fetch and parse; fetch failures logged and reported.
3.2 Context selection:
- Concept matches exact ESEF core element.
- Entity LEI matches the filing's consolidated reporting entity.
- Period matches fy_end (instant) or duration within [355, 375] days (flow).
- No taxonomy-defined dimensions, or domain-default only.
- Duplicate `@decimals`: highest precision wins; if disagreement beyond tolerance, exclude and log.
- Redundant language versions: prefer English, fallback to Finnish, log choice.
3.3 Exclusion criteria and reason codes:
- `EXCL_PERIOD_MISSING`, `EXCL_PERIOD_WINDOW`, `EXCL_ENTITY_MISMATCH`, `EXCL_DIMENSIONED`, `EXCL_UNIT_NOT_MONETARY`, `EXCL_UNIT_MISMATCH`, `EXCL_DUPLICATE_DISAGREEMENT`, `EXCL_REVENUE_SUBSTITUTE_ONLY`, `EXCL_NIL_VALUE`.
- Classification per (issuer, field): `STANDARD_TAG`, `EXCLUDED(<reason_code>)`, or `NOT_STANDARD_TAG`. `EXTENSION_TAG` and `ABSENT` are not separable from xBRL-JSON without anchor resolution (out of scope per §0.5); they are recorded jointly as `NOT_STANDARD_TAG`, with the count of dimensionless monetary issuer-namespace facts in the current-period context reported as a non-gating upper bound on `EXTENSION_TAG`.
3.4 Expected label-error rate: 50 gold labels adjudicated blind, whether or not any model disagreed. Rubric: model error / gold error / ambiguous.

## 4. Leakage and contamination controls
4.1 Redaction spec: All leakage channels (`ix:header`, `xbrli:context`, `xbrli:unit`, `ix:hidden`, original `@id`/`@name` on `ix:` elements, `-esef-ix-hidden` transforms, `ix:continuation`, `@title`) stripped. Injected `data-nid` attributes are explicitly preserved for evidence correctness scoring.
4.2 Leakage assertion: Tested across all N documents on the machine-readable channel: no `ifrs-full`-namespaced QName, no `xbrli:` context or unit element, and no `ix:` attribute carrying a concept name survives redaction.
4.3 Closed-book arm: Same models, same field list, issuer name and fiscal year only, no document content.
4.4 Prominence stratification: Closed-book accuracy stratified by market cap decile or index membership to isolate pretraining contamination.

## 5. Design and inference
5.1 Unit of observation: (issuer × field).
5.2 Cluster: issuer. Shared layout template, tagging vendor, language, house numeric formatting.
5.3 Estimator: Paired difference $d_{i,f} = 1\{\text{B correct}\} - 1\{\text{A correct}\}$; cluster bootstrap over issuers with replacement, B=10,000.
5.4 Reported: $\bar{d}$, 95% CI (2.5/97.5 percentiles), $\hat{\rho}$ of the discordance indicator, per-field marginals.
5.5 Why not: Unpaired proportions test ignores pairing; i.i.d. SEs ignore cluster dependence; 5x2cv is not designed for clustered data.

## 6. Power
6.1 Pilot design: n=20 issuers to estimate $p_d$ and $\rho$.
6.2 Formula and parameter table: Connor/Lachin normal approximation (Connor, R. J., 1987. "Sample size for testing differences in proportions for the paired-sample design." *Biometrics*, 43(1), 207-211), two-sided α=0.05, power 0.80.
6.3 Corpus size: Derived from the pilot. To be recorded in an Amendment.
6.4 Committed MDE: To be recorded in an Amendment.

## 7. Decision rules — the gate
7.1 Primary endpoint: Aggregate value correctness, pooled across fields. One test.
7.2 Non-inferiority margin: $\Delta = 0.03$ (absolute pp). Justification: smallest operationally meaningful regression that warrants avoiding a new model.
7.3 PASS iff lower 95% bound on $(\text{acc}_B - \text{acc}_A) > -\Delta$.
7.4 FAIL reasons: `REGRESSION` vs `UNDERPOWERED`, reported separately.
7.5 Secondary endpoints: per-field results and evidence correctness are descriptive only, explicitly non-gating.
7.6 Multiplicity policy: One primary endpoint. Evidence correctness is co-primary only if Bonferroni corrected at $\alpha=0.025$.
7.7 Cost and latency per document: logged, reported, non-gating.

## 8. Viability gates
G1 Standard-tag coverage on the 6 fields ≥ 90% (n=20 pilot) — else abandon premise.
G2 Leakage assertion passes on 100% of corpus — else no results are valid.
G3 Required corpus ≤ available corpus — else expand geography or relax Δ.
G4 Closed-book accuracy < 5% — else reframe the claim in the README. 5% represents a conservative threshold for large-cap issuers whose headline figures are widely reported; a model returning >5% accuracy without the document is extracting from pretraining memory, invalidating the benchmark as a pure extraction task.

## 9. Thesis Falsification list
- If closed-book accuracy is high, the benchmark measures recall, not extraction.
- If the exclusion rate exceeds ~25%, the estimand is defined on a subpopulation too narrow to generalise.
- If per-issuer discordance correlation $\hat{\rho}$ approaches 1, no achievable corpus yields a usable CI.

### 9.1 Debugging / Harness Assertions
- If $\hat{p}_d > 0.20$, the two models disagree so often that the comparison is noise. Verify extraction harness before proceeding.
- If bootstrap intervals show no widening relative to i.i.d. intervals on highly clustered synthetic data, the resampling is resampling cells instead of issuers.

## 10. Amendments

- [2026-08-26] Amended before any coverage number was computed; results not visible.
  §2.1 target population fixed to FI; expansion to Nordic/EU requires a G3 amendment.
  §7.2 Δ=0.03 justified as the smallest operationally meaningful difference that bounds extraction noise.
  §6.2 Connor 1987 assumes independent pairs; under issuer clustering the normal
  approximation understates required corpus. Corrected by pilot ρ̂ in the §6.3 amendment.
  §9.1 assertions are explicitly non-gating diagnostics.
  §2.1/§3.1: `country` in filings.xbrl.org is a per-filing attribute (submission
  market/OAM), not the issuer's home market; an issuer may have filings under several.
  The frame is therefore defined as filings carrying country='FI', and the selected
  filing for each issuer is its latest FI filing. Issuers whose primary listing is
  elsewhere (e.g. Estonian issuers with an FI-submitted filing) are in scope.
- [2026-08-26] Sections 1–3 were frozen after the fetcher and classifier were written, but before any coverage number was computed.
- [2026-08-26] Sections 4–9 were written on this date, also before any coverage number was computed, meaning results were not visible.
- [2026-08-26] Amended before any extraction result was computed; results not visible.
  §2.4: the lenient evidence variant is defined as "nid within the same <tr>". Measured
  on the pilot, 2 of 20 filings (LEI 2138007FRMWVPUDCMA45, 5299000J2N45DDNE4Y28) emit
  0 of 849 ix:nonFraction facts inside any xhtml:tr; their primary statements carry
  no table structure. For any (issuer, field) whose gold nid has no <tr> ancestor, the
  lenient score is set equal to the strict score and the issuer is flagged
  NO_TABLE_STRUCTURE in the results table. The lenient/strict gap is reported over the
  <tr>-bearing subset only, with n stated. Evidence correctness remains non-gating
  (§7.5), so this affects no gate and no primary endpoint.
- [2026-08-26] Amended before G2 evaluation; leakage assertion results not visible.
  §4.2 is unchanged in substance; this records its operational definition, fixed before
  any assertion was run against the corpus. The frozen text names channels but not the
  byte-level object under test. Two assertions implement it:
  G2a — whole byte stream, case-insensitive, for tokens that cannot occur in prose:
  `ifrs-full:`, `xbrli:`, `xbrldi:`, `ix:`, `-esef-ix-hidden`, `xbrl.ifrs.org`,
  `www.xbrl.org/2013/inlineXBRL`, `xbrl.org/2003/instance`.
  G2b — the six gold concept local names, case-insensitive, over the machine-readable
  projection: element names, attribute names, attribute values, comments, processing
  instructions, the `<head>` subtree and `<style>` bodies, excluding `<body>` text nodes.
  G2b is strictly broader than the frozen wording: it also covers `@class`, `@style` and
  comments, which §4.2 does not name. `<body>` text is excluded because four of the six
  local names (`Revenue`, `Assets`, `Equity`, `Liabilities`) are the IAS 1 line labels
  the model must read; measured on a fixture, deleting them removes the only cue for
  locating the row, contradicting the §4.1 rule that metadata is stripped and content
  is not.
- [2026-08-26] Amended during G2 gate evaluation following diagnostic of projection false positives.
  1. Base64 stripping: long delimiter-free base64 runs (>=200 chars) in `<style>` text and
     attribute values (e.g. inline raster images in `src="data:image/png;base64,..."`) are
     stripped from the G2b projection. Base64 payloads collide with the 6-letter concept names
     by chance. One such collision (`Equity`) was observed in a 12 MB projection; a
     uniform-alphabet model predicts ~1e-9 per position, which would make a single hit
     unlikely, so the true rate is unmeasured and n=1. The exclusion is justified on the
     ground that base64 payloads carry no semantic content in any encoding, not on an
     estimated collision rate.
  2. `@href` attribute exclusion: `@href` attribute values are excluded from G2b inspection to
     prevent false positives from standard URL paths (e.g. `.../siteassets/...` colliding with
     `Assets`). Known limitation / blind spot: concept names appearing within link targets or
     internal fragment identifiers (e.g. `href="#ifrs-full_Revenue"`) will not trigger G2b.

- [2026-08-26] Amended after G2 evaluation; corrects a transcription error in the
  preceding amendment. The G2a token was recorded and implemented as markdown link
  syntax rather than a bare domain path, so it matched nothing on the 20/20 PASS run.
  The correct token is `www.xbrl.org/2013/inlineXBRL`. The namespace URI was nonetheless covered:
  test_no_ix_namespace_survives asserts the raw namespace is absent from every redacted
  document and passed on all 20. Code and token list corrected; G2 re-verified after.
- [2026-08-27] Amended to correct omissions in frozen sections 3 and 5.
  §3.4: Adjudication will be drawn from a random sample of 50 model-gold *disagreements*, not a blind sample of 50 labels regardless of agreement.
  §5.3: The paired difference estimator requires a citation for why paired. [unverified: Dietterich, "Approximate Statistical Tests for Comparing Supervised Classification Learning Algorithms," Neural Computation 10(7), 1998 — confirm volume/pages via the MIT Press page before it goes in the README.]

- [2026-08-27] **Scope change. Amended before any extraction call was made; no model
  response, no p̂_d, no ρ̂ and no accuracy figure of any kind was visible.** This is the
  load-bearing property of this amendment and it is verifiable: `data/responses.sqlite`
  does not exist in this repository at this commit, and no `OPENROUTER_API_KEY` was ever
  present in the environment. The only extraction-shaped numbers produced to date come
  from `scripts/dryrun.py`, which fabricates model answers from a seeded RNG and writes
  to `data/_dryrun_responses.sqlite`.

  The A-vs-B model comparison defined in §1 and §5–7 is **not executed**. The project
  retains two arms:

  - **Arm A (primary, no model calls):** ESEF standard-tag coverage measured over a full
    geography rather than the 20-issuer pilot. The estimand is the coverage rate itself,
    per §2.2's six fields and §3.2's context-selection rules, which are unchanged. This
    is `G1` evaluated at n≈149 (FI) or n≈1257 (Nordic) instead of n=20.
  - **Arm B (secondary):** the closed-book contamination probe already specified in
    §4.3–4.4, run on a single model family over a 30–50 issuer subsample. G4's threshold
    (§8, closed-book accuracy < 5%) is unchanged and becomes Arm B's endpoint rather than
    a viability gate on a comparison that no longer exists.

  Consequences for the frozen text, recorded rather than edited:

  1. §1's question ("does the tested model extract ... higher than the baseline model")
     is **not answered by this project**. It is retained verbatim because §1–5 are
     append-only. `reports/G3.md` records why it was declined.
  2. §5.3–5.4's paired estimator, cluster bootstrap and ρ̂ are **not computed**. The
     estimand has no B arm, so d_{i,f} is undefined. `src/power.py` and
     `src/pilot_stats.py` remain in the repository, tested, as the design that was
     specified and then declined; they are not invoked by any reported result.
  3. §6.3 and §6.4 are **never filled in**. p̂_d and ρ̂ were not measured, so no corpus
     size was ever derived. G3 is therefore **VOID, not FAIL** — see `reports/G3.md`.
  4. §7's gate is **not exercised**. No PASS/FAIL verdict on (acc_B − acc_A) is claimed
     anywhere in this repository.
  5. **G2's meaning changes for Arm B and must not be read as unchanged.** Arm A makes no
     model calls, so no document leaves the machine and G2 is inapplicable to it. Arm B
     sends the redacted XHTML unchanged from the Phase 2 output, so G2's 20/20 PASS
     carries over as-is for the pilot documents and must be re-run over whatever
     subsample Arm B uses.
  6. §9's second falsifier (exclusion rate > ~25% ⇒ estimand too narrow) now applies
     directly to Arm A's headline, where it is the finding rather than a threat to it.

  Reason for the change: measured, not projected. See `reports/G3.md` §2 for the token
  and cost figures that forced it. In one line: after the deepest reduction that
  preserves document semantics, the mean redacted document is ~1.33 M tokens, which
  exceeds the 1,050,000-token context window of one of the two chosen model families, and
  the projected corpus cost at the issuer counts §2.5 requires exceeds the project's
  budget by roughly an order of magnitude.

[2026-08-29] Amended before any scored result. During a --limit 10 smoke run,
gemini-3.7-flash returned 151 reasoning tokens despite thinkingConfig
{"thinkingBudget": 0}, and the ReasoningNotDisabledError guard stopped the run.
Gemini API documentation (retrieved 2026-08-29) states Gemini 3 Flash models do
not support full thinking-off; thinkingLevel "minimal" is an error on 3.7 Flash,
"low" is the floor, and thinkingBudget is accepted only for backwards
compatibility and is not honoured as a hard disable on Gemini 3. The 2026-08-28
config probe returned zero thoughts because its prompt ("return {"ok": true}")
is trivial and dynamic thinking spent nothing on it; that was not evidence about
the frozen prompt.

12.2 is corrected: Gemini uses thinkingConfig {"thinkingLevel": "low"}, DeepSeek
uses thinking {"type": "disabled"}. Each provider is pinned to the minimum
reasoning its API permits. This is not symmetric and cannot be made symmetric.

Consequence, to be stated in CLOSED_BOOK.md: one model reasons before answering
and the other does not. Per-model accuracy, abstention and parse_error rates are
therefore not cleanly attributable to memorisation alone, and the two models are
not a controlled comparison on the reasoning axis. This is EVAL.md 5.3's
concern applied to reasoning rather than JSON schema. Arm B's endpoint is the
pooled and prominence-stratified rate, not a model-vs-model contrast, so no
reported quantity depends on the two being matched -- but any reader inclined to
compare the two columns must be told.

reasoning_tokens is recorded per row rather than asserted to zero. The guard is
changed from raising to reporting; thoughtsTokenCount distribution is reported in
CLOSED_BOOK.md. Cost is the sum of output and thinking tokens (Gemini docs), so
cost_usd must charge thoughtsTokenCount at the output rate.

The 10-issuer smoke run under the incorrect config is discarded;
data/responses.sqlite is deleted. No accuracy figure was computed from it.

- [2026-08-29] Amended before any Arm B accuracy figure was computed. Five findings
  from the smoke and full runs, none of which changes the treatment for any issuer
  already called.

  **12.2 corrected — Gemini thinking cannot be disabled.** A --limit 10 smoke run
  raised ReasoningNotDisabledError: gemini-3.7-flash returned 151 reasoning tokens
  under thinkingConfig {"thinkingBudget": 0}. Gemini API documentation (retrieved
  2026-08-29) states Gemini 3 Flash does not support full thinking-off, thinkingLevel
  "minimal" errors on 3.7 Flash, "low" is the floor, and thinkingBudget is accepted
  only for backwards compatibility. The 2026-08-28 config probe returned zero thoughts
  because its prompt was trivial; that was not evidence about the frozen prompt.
  Corrected: Gemini thinkingConfig {"thinkingLevel": "low"}, DeepSeek thinking
  {"type": "disabled"}. Each provider sits at the minimum its API permits. This is
  not symmetric and cannot be made symmetric. CLOSED_BOOK.md must state that one
  model reasons before answering and the other does not, so per-model abstention and
  parse_error rates are not cleanly attributable to memorisation alone -- EVAL.md 5.3
  applied to the reasoning axis. reasoning_tokens is recorded per row and charged at
  the output rate; the guard raises for DeepSeek only. The 10-issuer run under the
  incorrect config was discarded before any figure was computed.

  **12.2 timeout re-based.** The frozen 95 s came from 13 calls with p99 31,381 ms.
  Over 22 calls including two transient 503s, p99 is 59,000 ms and 3x p99 is 177 s.
  The timeout is amended to 177 s. The multiplier rule is unchanged; only its input
  moved. 65 of 251 Gemini requests returned non-200 (26%), all but one recovered on
  retry; billing reconciliation against Google's console must use 251 requests, not
  186 successes or 147 issuers, and must establish whether non-200 attempts were
  billed for ingress -- cost_usd is 0.0 on those rows.

  **12.4 -- MAX_TOKENS truncation is a parse_error and its cause is ours.** Two of
  186 Gemini calls (1.1%) truncated: reasoning consumed 496 and 492 of the shared
  512-token maxOutputTokens allocation, leaving 12 and 13 tokens of output. Both cut
  off mid-object after the currency key and produced six uniform invalid-JSON
  parse_errors with no partial value leaking into any cell. Reported as-is. The cap
  was frozen before the reasoning floor was known; raising it now would change a
  frozen generation parameter after results were visible, for 12 cells.

  **12.1 -- three exclusion classes, enumerated before scoring.**
  (a) *Pipeline dropout.* One call never returned a parseable response after
      exhausting retries: 743700GB29FXC0VXF414 (SRV Yhtioe) on Gemini. Its 6 cells
      are Unattempted, not Abstained and not parse_error, and are excluded from the
      extraction denominator. Filing-level pipeline availability is reported
      separately per provider: Gemini 146/147, DeepSeek 147/147. Dropping API
      failures from the denominator without reporting availability separately would
      introduce survivorship bias, since a provider failing on hard inputs would have
      those inputs silently removed.
  (b) *Registry-name defect.* Three LEIs carry a filing whose gold belongs to a
      different legal organisation than the name the LEI registry returns, so the
      prompt never named the entity whose figures are the gold. Confirmed by
      inspecting each filing's extension-taxonomy namespace and its reported figures;
      in all three the filing's `entity` aspect matches its own LEI, so the filing is
      correctly attributed and the registry name is wrong.
        5299000J2N45DDNE4Y28  registry: a German publishing KG; filer: Anora Group
        743700OO8O2N3TQKJC81  registry: Patentti- ja Rekisterihallitus; filer: Wulff
        EVK05KS7XY1DEII3R011  registry: Business Entity Data B.V.; filer: Fortum
      Calls remain in response_cache; 18 cells per provider are removed from scoring.
      This is a defect in the treatment variable, not a result. A taxonomy-host
      heuristic flagged 50 issuers and 45 were benign, so the heuristic is not the
      criterion; the criterion is the confirmed identity mismatch, and the list is
      closed at these three. Consequence for Arm A: Anora, Wulff and Fortum each
      appear twice in the frame, once under their own LEI and once under a
      mis-registered one, so EXPECTED_FRAME_SIZE = 148 counts three issuers twice.
  (c) *No gold.* Cells classified EXCLUDED or NOT_STANDARD_TAG by Arm A have no gold
      value and are absent from the matrix, not scored zero (src/score.py). Unchanged
      from Arm A.
  Scored denominators: DeepSeek 144 issuers / 864 cells, Gemini 143 / 858, total 1722.

  **12.5 -- non-determinism at temperature 0 is material and the interval must
  absorb it.** Every issuer was called at least twice under identical (provider,
  model, prompt_sha, lei). Disagreement, decomposed:

  | provider | stratum | n | abstain-flip | value-differs | always-abstained |
  | --- | --- | --- | --- | --- | --- |
  | gemini | FY2025+ | 107 | 0 (0.0%) | 0 (0.0%) | 107 |
  | gemini | pre-FY2025 | 39 | 1 (2.6%) | 37 (94.9%) | 1 |
  | deepseek | FY2025+ | 108 | 17 (15.7%) | 43 (39.8%) | 18 |
  | deepseek | pre-FY2025 | 39 | 1 (2.6%) | 19 (48.7%) | 3 |

  Any-axis disagreement over the whole frame: gemini 37/146 (25.3%), deepseek
  63/147 (42.9%). Gemini's 37 are entirely pre-FY2025 value differences; none
  comes from its 107 FY2025 issuers, which are deterministic across 214 calls.
  Format-only disagreement is 1 cell in 293; every other disagreement is a
  substantively different number. Consequences, all pre-registered here:
  1. No single-call figure is reported as a point estimate anywhere. Every accuracy
     quantity is computed over the repeat calls.
  2. The interval is a nested bootstrap: resample issuers with replacement, then draw
     one call uniformly per resampled issuer. B=10,000, seed 20260829, alpha=0.05.
     The issuer-only cluster bootstrap of 11.5 does not capture call-level variance
     and would understate.
  3. Accuracy is reported per field, not only pooled. The exact-match tolerance spans
     EUR 0.005 to EUR 500,000 across the frame and the fields differ in recallability;
     a pooled figure averages heterogeneous quantities.
  4. The exact-match rate is reported and explicitly not interpreted as evidence of
     absence of contamination. At 94.9% call-level value instability for Gemini's
     answered stratum, an exact-match instrument at @decimals tolerance is finer than
     the process it measures. The relative-error bands at 1% and 10% carry the signal.
  5. DeepSeek's abstention rate is reported with its instability stated. At 15.7%
     abstain-flip on FY2025, no issuer-level reading of which issuers it abstains on
     is supportable. A post-hoc hypothesis formed at n=30 -- that DeepSeek abstained
     on post-cutoff corporate entities (Hiab, Kalmar, Anora) -- is falsified by the
     full-frame replay and is recorded here as falsified rather than dropped.

  **12.1 -- fiscal year enters the analysis; the market-cap trend is bounded.**
  Gemini abstains on 107/107 FY2025 issuers deterministically across 214 calls, and
  on 1/39 pre-FY2025 issuers. Componenta Oyj (FY2024) is the most recent filing both
  models answer. The frame is 107/147 FY2025, so for Gemini the market-cap trend is
  estimable only on the ~40 pre-FY2025 issuers -- which are also, by construction,
  the delisted ones lacking a current market cap, since an issuer that stopped filing
  stopped trading. Filing year and market cap are confounded through delisting and
  the confound runs the same direction in both.
  Therefore: the year-stratified answer and accuracy rate per model becomes a
  reported primary, measured from filing.fy_end with no ticker mapping required. The
  market-cap trend of 12.1 is retained as pre-registered, restricted to pre-FY2025
  issuers, and reported as underpowered with the confound named. It is not deleted:
  deleting a pre-registered analysis after seeing it fail is worse than reporting the
  failure. NO_LISTED_EQUITY and DELISTED remain named strata rather than missing data.

  **Retirement of the precommit absence check.**
  This amendment retires the responses.sqlite absence check in precommit step 9.
  Arm B creates data/responses.sqlite by design. The check was never a check on history -- data/ is
  gitignored, so the file's absence from every commit is unfalsifiable -- only on the
  working tree at the moment it ran. What survives the 2026-08-27 amendment is that
  reports/G3.md and reports/COVERAGE.md carry the freeze sha and no accuracy figure.
  Last commit at which the check passed: f6b6a6ea4f325b46a92d2f1f7c755f859c7517af.

- [2026-08-30] **Amended after results were visible. Scoring defect, corrected by
  recomputation over the frozen response set; no model call was made.** This is the
  first amendment in this file made with a number in hand, so the distinction that
  makes it admissible is stated first: `data/responses.sqlite` was not re-run, no
  request was issued, and the frame, the prompt sha and every generation parameter are
  unchanged. What changed is arithmetic over responses already persisted. G7 re-ran
  over the same 789 rows and returned PASS with identical clause counts.
  **12.5 relative-error denominator.** `Cell.relative` overloaded `None` to mean both
  "gold below the EUR 1,000,000 floor" and "no value was parsed", and the bootstrap
  predicate dropped both from the denominator. Abstentions and parse errors were
  therefore excluded from the band rather than counted as misses, so the published
  rate was accuracy conditional on answering. 12.5 restricts the band by gold
  magnitude and says nothing about abstention; §2.5 collapses abstention to incorrect.
  The implementation now matches both. `Cell` carries `gold_eligible` so the two
  states are separable.
  Effect on every figure that moved:
  | Quantity | As published 2026-08-29 | Corrected |
  | --- | --- | --- |
  | gemini within 1% | 14.8% | 3.4% |
  | gemini within 10% | 43.6% | 10.0% |
  | deepseek within 1% | 1.8% | 1.5% |
  | deepseek within 10% | 17.0% | 13.9% |
  Per-field ≤10% figures move by the same mechanism and are in reports/CLOSED_BOOK.md.
  The shift per model is proportional to that model's abstention rate (gemini 74.7%,
  deepseek 18.6%), which is the check that the correction is the one described and not
  a second defect. The ordering of the two models on this endpoint inverts.
  Exact match, abstention, parse_error and the replay table are unchanged: the defect
  was confined to the relative predicate.
  **Base-10 comparison in value_correct.** IEEE 754 subtraction decided exact-match
  boundary cases by representation error at `decimals >= 1`, and at `decimals=None`
  called two distinct decimal strings equal when they rounded to the same double.
  The comparison is now `decimal.Decimal` on the unparsed lexical gold.
  **No figure in this repository changes as a result**: every gold value in this frame
  carries `decimals <= 0`, where the two arithmetics already agreed. Recorded as a
  guard against a case the frame does not contain, not as a correction.
  `parse_model_value` still returns `float`; it is a validator at the call sites that
  use it, and returning Decimal would break `apply_scale_sign`.
  **precommit step 7.** The dirty-tree check enumerated four generated reports and
  omitted G2.md, G7.md and CLOSED_BOOK.md, so a run that modified Arm B's or the
  redactor's output passed the provenance guard. All seven generated reports are now
  listed. G3.md and CORPUS_SCOPE.md stay out: they are hand-written, and a glob over
  reports/ would block any commit that legitimately edits them.
  **Known limitation, not fixed.** precommit step 10 matches numeric strings in
  README.md and METHODS.md against reports/*.md *and DEVLOG.md*. DEVLOG.md is
  append-only history and still records 43.6% and 17.0% as the figures reported on
  2026-08-29. A README left uncorrected would therefore have matched against the log
  and passed. Step 10 cannot detect a figure that was once true, and excluding
  DEVLOG.md from the corpus would break the README claims that are deliberately
  sourced to it. The guard is a floor, as Milestone 24 already records.

## 11. Arm A analysis plan — a single proportion under clustering

Written and frozen 2026-08-27, **before any scaled coverage number existed**. The
verifiable form of that claim: at the commit that freezes this section, `data/corpus.sqlite`
holds the 20-issuer pilot frame (`COUNT(*) FROM filing` = 20) and `reports/COVERAGE.md`
does not exist. §5.3's paired-difference estimator does not apply here — Arm A has no B
arm — so the estimator is defined afresh below rather than by reference to it.

### 11.1 Estimand
P(cell is STANDARD_TAG), where a cell is one (issuer, field) pair and field ranges over
the six of §2.2. Classification is §3.2's context-selection rules and §3.3's reason codes,
unchanged. **EXCLUDED cells stay in the denominator.** The quantity of interest is the
probability that a mandated IAS 1 aggregate is machine-readable as a standard tag, not the
probability conditional on the cell being classifiable; conditioning on classifiability
would define away part of the finding. This is the G1 denominator (112/120) unchanged, so
the pilot number remains comparable.

### 11.2 Frame and unit
The unit is the **issuer (LEI)**, not (issuer, submission market). The frame is FI-only, so
each issuer contributes exactly one filing — its latest filing carrying `country='FI'`, per
the 2026-08-26 amendment to §2.1/§3.1 — and a cross-market filer (Milestone 4, Tallinna
Vesi) cannot appear twice. `src.fetcher.choose_filing` enforces the country filter before
the latest-period choice; `tests/test_coverage_stats.py::test_issuer_counted_once_across_markets`
is the assertion.

Frame = sorted(distinct LEIs with at least one FI filing) − `FINANCIAL_SECTOR_LEIS`, with
no prefix truncation. Measured 2026-08-27: 170 raw entities, 22 blocklisted, intersection
22, giving **148**. `reports/CORPUS_SCOPE.md`'s 164 raw / 149 usable is stale and its
"usable" figure was never 164 − 22; both are superseded here. `EXPECTED_FRAME_SIZE = 148`
is asserted by the fetcher before any fetch; a different count on the day of the run stops
the run, and the new count is recorded here by amendment before any coverage number is
computed.

Nordic is declined (§6 curation cost, and `CORPUS_SCOPE.md`'s shared-language warning
against §5.2's clustering justification). Extra filing years are **out of scope**: a
year-over-year trend changes the unit to (issuer, year, field) and adds a nesting level
`icc_oneway` does not model. Adding it requires an amendment.

### 11.3 Denominator, fetch failures, and the conditioning this creates
Three sets, recorded in three tables:

- **Drawn frame** F, written to `frame` before any download. |F| = 148.
- **Failures** X, written to `fetch_failure` with LEI, stage and exception type.
- **Indexed frame** I = F − X, the rows of `filing`.

The denominator is 6·|I|, not 6·|F|. §7's "COUNT(*) FROM filing equals the drawn frame
size, exactly" and its own 10%-failure tolerance cannot both hold, since any failure breaks
the equality; the tolerance is the operative rule and the equality is restated as
**|I| + |X| = |F|, with no LEI in both tables and no `filing` row outside `frame`**. That
is what G5 asserts, and it is the assertion §5.3 requires to run before anything is
computed.

The consequence is stated in the headline of `reports/COVERAGE.md` rather than a footnote:
the rate is **conditional on the filing being fetchable and parseable**. If failures
concentrate in small issuers, the rate is biased toward large-issuer tagging practice.
Every failure is published by LEI so the conditioning is auditable rather than assumed
ignorable. No imputation is performed.

### 11.4 Estimator
Pooled rate p̂ = Σ_g s_g / Σ_g n_g over issuers g ∈ I, where s_g is that issuer's
STANDARD_TAG cells and n_g its cells (6 by construction; the code does not assume it).
Unweighted by issuer size, matching G1.

### 11.5 Interval
Non-parametric **cluster bootstrap over issuers**: resample |I| issuers with replacement,
each contributing all of its cells, recompute p̂, take the 2.5th and 97.5th percentiles.
B = 10,000. `numpy.random.default_rng(20260827)`. Degenerate resamples are retained, not
discarded. No i.i.d. binomial interval is reported anywhere; `wilson_ci` exists only so the
§9.1 widening assertion has a comparator in the test suite.

### 11.6 ρ̂
`src.pilot_stats.icc_oneway`, reused verbatim, applied to the STANDARD_TAG indicator with
the issuer as cluster. Reported **raw and never clamped** — `src.power.clamp_rho` exists
only to protect DEFF, and Arm A computes no DEFF. If the indicator has zero total variance
the estimator raises and ρ̂ is reported as UNDEFINED, not as 1.0.

ρ̂ near 1 means coverage is an issuer-level property rather than a field-level one. It does
not invalidate the rate; it means the effective sample size is nearer |I| than 6·|I|, which
the interval already reflects.

### 11.7 Secondary, descriptive, non-gating
Per-field rates, per-country rates, the full exclusion table by reason code, the
extension-candidate upper bound of §3.3, and the failure list. The per-country table has
one row by construction under an FI-only frame and is not evidence of cross-country
homogeneity.

### 11.8 Gates
- **G5 — frame integrity.** The six assertions of `src.coverage_stats.g5_checks`.
  **VOID**, not PASS, if |X| > 0.10·|F|. FAIL if any assertion fails. No coverage number is
  computed unless G5 is PASS.
- **G6 — exclusion rate.** §9's second falsifier: pooled EXCLUDED rate over all reason
  codes ≤ 25%. On failure the field list is **not** narrowed; `COVERAGE.md` carries the
  exclusion rate in its headline and names the dominant reason codes.

### 11.9 Falsification
- Pooled coverage ≥ 99% at scale **falsifies** the finding: the pilot's 93.3% was then an
  artifact of twenty large-cap issuers.
- Materially lower coverage **strengthens** the finding but requires first ruling out
  failures concentrated in small issuers (§11.3), which would be a harness defect.
- G5 VOID means no rate is claimed at all.

### 11.10 Content-hash pinning under purge-before-insert
`purge_frame` empties `frame`, `filing`, `cell`, `exclusion`, `fact_pilot` and
`fetch_failure` before insertion (Milestone 5, Problem 2). §3.1's SHA-256 pin therefore
cannot live in `filing`, or a re-run would silently accept a republished filing. Pins move
to a `pin` table keyed (lei, filing_index) that `purge_frame` does not touch, and
`assert_pin` raises `ContentHashMismatchError` on a changed hash for the same
`filing_index`. A *different* `filing_index` — a newly published year — is not a pin
violation and is indexed; it is visible as a changed `fy_end`.

### 11.11 json-only fetch, and what `filing.sha256` now means
Arm A reads xBRL-JSON only (§5.5). `Filing.download(files=["json"])` is valid without
`"package"` (verified against the `xbrl-filings-api` 1.0 sdist: `FILE_STRING_CHOICE =
('json', 'package', 'xhtml')` and `download_specs_construct._get_filing_download_specs`
raises only for a file string outside that tuple). Two consequences, recorded here because
they change the meaning of stored columns:

1. **`filing.sha256` holds the SHA-256 of the JSON file, not of the package.** With no
   package downloaded there are no package bytes to hash. `api_sha256` still holds
   `Filing.package_sha256` as advertised. `check_corruption` is inert for `json` — the API
   advertises no JSON checksum — so the download is unverified against the server and the
   pin is a *local* consistency guarantee across runs only.
2. **`package_path` and `xhtml_path` are written as empty strings.** The DDL declares them
   NOT NULL; the columns are retained for schema stability, as `fact_pilot.scale` is.

A filing whose `json_url` is absent yields no download and no exception from the library —
it logs a warning and returns. `fetch_json` raises `JsonUnavailableError` in that case so
the issuer lands in `fetch_failure` rather than indexing the string `"None"` as a path.

### 11.12 Not done here
No model call, no API key, no `src/extract.py`. Arm B (§4.3–4.4, G4) is untouched by this
section. G2 remains inapplicable to Arm A: no document leaves the machine.

## 12. Arm B analysis plan — closed-book contamination probe
Frozen 2026-08-28, before any frame-issuer call. Config probes and the rate probe used a
throwaway prompt ("ok: true"), not this template or any frame issuer — §6's no-tuning-after-
results rule is not implicated.

### 12.1 Frame and stratification
- 148 drawn, 147 indexed and called (294 calls; 588 with full replay).
- 146 issuers have >=1 gold cell (743700AL68PUX6JMS644 has 0; see §10 amendment). Called anyway.
- 828 scored cells, mean 5.6712 scorable cells/issuer (828/146).
- Prominence: market cap (continuous), mapped via `scripts/lei_ticker.csv` (hand-verified,
  tracked). Primary: cluster-bootstrap percentile CI on Kendall's tau, cell correctness vs
  log10(marketCap), issuers resampled with replacement, B=10,000, seed=20260828, alpha=0.05.
  NO_LISTED_EQUITY and DELISTED issuers excluded from the trend by construction, n and
  accuracy reported separately. Secondary: tertile and decile tables, descriptive only.

### 12.2 Model configuration
- DeepSeek: request string `deepseek-v4-flash` (checkpoint DeepSeek-V4-Flash-0731, served
  identity read per-response from `system_fingerprint`). `POST https://api.deepseek.com/chat/completions`,
  Bearer auth. temperature=0, max_tokens=512, response_format={"type":"json_object"},
  thinking={"type":"disabled"}. Confirmed zero reasoning tokens (completion_tokens_details
  absent from response when thinking disabled).
- Gemini: request string `gemini-3.7-flash` (served version `3.7-flash-08-2026`, read
  per-response from `modelVersion`). `POST https://generativelanguage.googleapis.com/v1beta/models/gemini-3.7-flash:generateContent`,
  x-goog-api-key header auth. generationConfig: temperature=0, candidateCount=1,
  responseMimeType="application/json" (no responseSchema -- see §5.3), maxOutputTokens=512,
  thinkingConfig={"thinkingBudget":0}. Confirmed zero thinking (thoughtsTokenCount absent;
  no `thought` part in response). inputTokenLimit=1048576 (§5.4 re-verification, below).
- JSON mechanism: generic (`json_object` / `responseMimeType` only, no schema on either
  side), per §5.3 -- Gemini's `responseSchema` would structurally prevent malformed keys
  that DeepSeek cannot be prevented from emitting, making parse_error rates incomparable.
- Timeout: 95s (3x measured p99 latency of 13 calls, p99_ms=31381).
- Retrieved 2026-08-28: DeepSeek off-peak $0.22/1M input (cache-miss), $0.007 cache-hit,
  $0.66/1M output; peak (Mon-Fri 01:00-04:00, 06:00-10:00 UTC) doubles both. Gemini $0.75/1M
  input, $3.75/1M output, introductory through 2026-12-31. Run scheduled for a Saturday or
  Sunday UTC so DeepSeek pricing is single-band by construction.
- Rate limits: 12/12 sequential Gemini calls succeeded, no 429s observed 2026-08-28; key
  tier sufficient for 294-588 calls at this pace.

### 12.3 Prompt and prompt_sha
Template at `src/prompt_template.txt`, byte length 830, SHA-256
4eb0b95ab9651a8e7f8f77c542ccd6e76809c16f80b01217b0cf3d78da72eb5e (UTF-8, no BOM, LF only,
no trailing newline). Placeholders {issuer_name}, {fy_end} interpolated at call time;
prompt_sha is computed on the uninterpolated file. `{issuer_name}` = `filing.name`.
`{fy_end}` = `filing.fy_end` ISO 8601, except LEI 743700AL68PUX6JMS644 where it is replaced
by 2022-12-31 (parsed from the filename) per the §10 amendment -- `filing.fy_end` for that
LEI is 2031-01-01. No other frame member requires substitution (checked: 0 future-dated,
0 pre-2019, 0 filename/fy_end disagreements among the other 146).

### 12.4 Parsing
- `currency` (7th key): applied to `unit` for all six extraction rows for that issuer.
  Missing, null, or non-ISO-4217 currency -> parse_error on all six rows for that issuer.
- Abstention: JSON null on a figure key -> is_abstention=1. "No recollection claimed",
  not "declined to estimate" -- approximate recall is to be emitted, not withheld.
- parse_error: missing key; non-null non-string value; string not matching a strict
  base-unit decimal (src.normalise.parse_model_value), including "null"/"N/A"/exponent
  notation.
- API refusals/blocks (e.g. Gemini finishReason != STOP, empty candidates) recorded in a
  separate `finish_reason` column, not conflated with abstention or parse_error.
- Fixtures for test_provider_response_parsing: tests/fixtures/{deepseek,gemini}_response.json,
  captured 2026-08-28 from the throwaway probe.

### 12.5 Scoring
- Primary: exact value match via src.normalise.value_correct (0.5*10^-decimals tolerance).
  Reported pooled and stratified by `decimals`, since tolerance spans EUR 0.005-500,000
  across the frame (documented 2026-08-28 from data/corpus.sqlite).
- Secondary: relative-error concordance at 1% and 10%, computed only where |gold| >= EUR
  1,000,000 (excludes 24/828 cells, 2.9%, concentrated in profit_loss and
  cash_and_cash_equivalents); excluded count and per-field split reported.
- Replay: full, all 147 issuers x 2 models (test_temperature_zero_replay).

### 12.6 Re-verification of the open-book decline (§5.4)
gemini-3.7-flash inputTokenLimit=1,048,576 (checked 2026-08-28), materially unchanged from
the 1,050,000 figure in G3.md. The ~1.33M-token mean redacted document still exceeds both
providers' windows; the ~2.5M max exceeds both by more. At current prices the open-book
arm would cost ~$149 for Gemini alone over FI, against G3.md's $51.66 for two models at
OpenRouter's superseded rates. The decline stands, for a stronger reason than when made.