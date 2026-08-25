# CORPUS_SCOPE

Status: **UNKNOWN — not yet measured.** This file is overwritten by
`uv run python src/fetcher.py scope`, which streams every filing page from
filings.xbrl.org with `flags=GET_ENTITY` and counts distinct `Entity.identifier` values.

| Scope | Distinct LEIs |
| --- | --- |
| FI | UNKNOWN |
| Nordic (FI+SE+NO+DK+IS) | UNKNOWN |
| EU-27 | UNKNOWN |

Cheapest command that resolves all three (single pass, one HTTP request per 200 filings):

    uv run python src\fetcher.py scope

Counting note: the repository contains ESEF, UKSEF (GB) and Ukrainian filings. EU-27 is the
union over the hardcoded member-state list in `fetcher.EU_COUNTRIES`; GB and UA are outside it.
The count is over all financial years present in the repository and precedes financial-sector
exclusion, so it is an upper bound on usable clusters G.
