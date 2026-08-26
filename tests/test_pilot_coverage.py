# tests/test_pilot_coverage.py
from __future__ import annotations

from src.pilot_coverage import Cell, g1_verdict

def test_g1_verdict() -> None:
    # 19 issuers is VOID regardless of standard-tag count
    assert g1_verdict([], 19)[0] == "VOID"

    pass_cell = Cell(
        lei="lei",
        field="field",
        classification="STANDARD_TAG",
        reason_code=None,
        detail=None,
        fact=None,
        extension_candidates=0,
    )
    
    # 20 issuers * 6 fields = 120 cells. 90% of 120 is 108.
    assert g1_verdict([pass_cell] * 108, 20)[0] == "PASS"
    assert g1_verdict([pass_cell] * 107, 20)[0] == "FAIL"