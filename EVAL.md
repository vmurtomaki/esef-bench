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