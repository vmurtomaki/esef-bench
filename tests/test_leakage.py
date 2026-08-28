"""Gate G2. Runs over every pilot document, not a sample."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from lxml import etree

from src.pilot_coverage import FIELDS
from src.redact import (
    ESEF_HIDDEN_STYLE,
    IX_NS,
    NO_NID_LOCALNAMES,
    NidRecord,
    concept_leaks,
    is_ix,
    local_name,
    redact,
    token_leaks,
)

XHTML_NS = "http://www.w3.org/1999/xhtml"


def all_text(root: etree._Element) -> str:
    return "".join(t for t in root.itertext() if isinstance(t, str))
GOLD_LOCAL_NAMES = tuple(spec.local_name for spec in FIELDS)
# Fixtures drawn from the official XBRL International Inline XBRL 1.1 example suite.
# Note: fixture_continuation.xhtml is byte-identical to fixture_standard_tags.xhtml.
FIXTURES = Path("tests/fixtures")
NUMERIC = re.compile(r"[0-9][0-9\u00a0\u2007\u202f .,]*")

# ESEF Reporting Manual Guidance 2.4.1. No supplied fixture exercises ix:hidden or the
# -esef-ix-hidden pointer, so the fixture is inline rather than a new file on disk.
HIDDEN_FIXTURE = (
    '<?xml version="1.0"?>'
    '<html xmlns="http://www.w3.org/1999/xhtml"'
    ' xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"'
    ' xmlns:xbrli="http://www.xbrl.org/2003/instance"'
    ' xmlns:link="http://www.xbrl.org/2003/linkbase"'
    ' xmlns:xlink="http://www.w3.org/1999/xlink"'
    ' xmlns:iso4217="http://www.xbrl.org/2003/iso4217"'
    ' xmlns:ifrs-full="https://xbrl.ifrs.org/taxonomy/2025-03-27/ifrs-full">'
    "<head><title>ACME</title></head><body>"
    '<div style="display:none"><ix:header><ix:references>'
    '<link:schemaRef xlink:href="http://acme.test/acme.xsd" xlink:type="simple"/>'
    "</ix:references><ix:resources>"
    '<xbrli:context id="D2025"><xbrli:entity>'
    '<xbrli:identifier scheme="http://standards.iso.org/iso/17442">X1</xbrli:identifier>'
    "</xbrli:entity><xbrli:period>"
    "<xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate>"
    "</xbrli:period></xbrli:context>"
    '<xbrli:unit id="EUR"><xbrli:measure>iso4217:EUR</xbrli:measure></xbrli:unit>'
    "</ix:resources><ix:hidden>"
    '<ix:nonFraction id="hf1" name="ifrs-full:Revenue" contextRef="D2025" unitRef="EUR"'
    ' decimals="-3" scale="3">9999</ix:nonFraction>'
    '<ix:nonNumeric id="hf2" name="ifrs-full:DescriptionOfAccountingPolicyForRevenue"'
    ' contextRef="D2025">SECRET POLICY TEXT</ix:nonNumeric>'
    "</ix:hidden></ix:header></div>"
    '<table><tr><td title="ifrs-full:Revenue label">Turnover</td>'
    '<td><span style="color:red;' + ESEF_HIDDEN_STYLE + ':hf1">9 999</span></td></tr>'
    '<tr><td>Result for the year</td><td><ix:nonFraction name="ifrs-full:ProfitLoss"'
    ' contextRef="D2025" unitRef="EUR" decimals="-3" scale="3" sign="-" id="vf1"'
    ' format="ixt:num-dot-decimal">1 234</ix:nonFraction></td></tr></table>'
    "</body></html>"
).encode("utf-8")


def _write(tmp_path: Path, name: str, data: bytes) -> Path:
    target = tmp_path / name
    target.write_bytes(data)
    return target


# The 20 pilot issuers, from the data/packages directory names at the G1 commit.
# Enumerated rather than globbed: a glob would silently absorb any future .xhtml
# under data/packages and change what G2 asserts over, without failing.
PILOT_LEIS: tuple[str, ...] = (
    "2138001CNF45JP5XZK38", "2138007FRMWVPUDCMA45", "213800D9O7FUQDH83V62",
    "213800EC6PW5VU4J9U64", "213800F2MJ5Z2TAQ1726", "213800SB6EOB8SSK9W63",
    "48510000I3W254YEMG75", "52990007AXNSS4PNX352", "5299000J2N45DDNE4Y28",
    "529900B52V1TUMW7FS54", "529900C4P88APHFZ5H47", "529900M13GM4VSTE6W80",
    "5493000M6TVS2X0KWC97", "5493000SDCOXVGZDWK18", "5493002B0GOVF42KWX33",
    "5493007050SJVMXN6L29", "5493009GY1X8GQ66AM14", "5493009YRUJJDCFF0R80",
    "549300A0JPRWG1KI7U06", "549300EF0CDEQZBMA096",
)
PACKAGE_DIR = Path(__file__).resolve().parents[1] / "data" / "packages"


def pilot_paths() -> list[Path]:
    """The 20 pilot source documents, from disk rather than from `filing`.

    Arm A purges `filing` and re-indexes it json-only (EVAL.md 11.11), so
    `xhtml_path` is empty on every row and the pilot rows are gone. G2 is scoped
    to the pilot documents (EVAL.md 11.12), which are named here rather than
    discovered. Root-anchored so the suite does not depend on the working
    directory. Returns [] when data/ is absent (gitignored); test_pilot_is_complete
    is what turns that into a visible G2 VOID rather than a silent pass.
    """
    paths: list[Path] = []
    for lei in PILOT_LEIS:
        paths.extend(sorted((PACKAGE_DIR / lei).glob("*.xhtml")))
    return paths


PILOT = pilot_paths()

_REDACT_CACHE: dict[Path, tuple[bytes, list[NidRecord]]] = {}


def redact_cached(source: Path) -> tuple[bytes, list[NidRecord]]:
    """redact() is pure and deterministic; 7 test functions x 20 documents = 140 calls
    for 20 distinct results. Cache keyed on path."""
    if source not in _REDACT_CACHE:
        _REDACT_CACHE[source] = redact(source)
    return _REDACT_CACHE[source]


# ---------------------------------------------------------------- G2, the gate assertion


def test_pilot_is_complete() -> None:
    """G2 is VOID, not passed, if the assertion ran over fewer than all 20 documents."""
    assert len(PILOT) == 20, f"pilot has {len(PILOT)} documents, not 20"


@pytest.mark.parametrize("source", PILOT, ids=lambda p: p.stem)
def test_no_gold_concept_localname_in_bytes(source: Path) -> None:
    """G2b: the six local names appear nowhere in the machine-readable projection.

    Not the full byte stream: `Revenue`, `Assets`, `Equity` and `Liabilities` are the
    IAS 1 line labels the model must read. See EVAL.md 4.2.
    """
    data, _ = redact_cached(source)
    assert concept_leaks(data, GOLD_LOCAL_NAMES) == []


@pytest.mark.parametrize("source", PILOT, ids=lambda p: p.stem)
def test_no_xbrl_token_in_bytes(source: Path) -> None:
    """G2a: whole byte stream, case-insensitive, tokens that cannot occur in prose."""
    data, _ = redact_cached(source)
    assert token_leaks(data) == []


# ---------------------------------------------------------------- supporting assertions


@pytest.mark.parametrize("source", PILOT, ids=lambda p: p.stem)
def test_no_ix_namespace_survives(source: Path) -> None:
    data, _ = redact_cached(source)
    root = etree.fromstring(data)
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        assert IX_NS not in el.tag
        for name in el.attrib:
            assert IX_NS not in name
    assert IX_NS.encode("utf-8") not in data
    assert None not in {v for v in root.nsmap.values() if IX_NS == v}


def test_hidden_section_removed(tmp_path: Path) -> None:
    source = _write(tmp_path, "hidden.xhtml", HIDDEN_FIXTURE)
    data, records = redact(source)
    lowered = data.lower()
    for trace in (b"9999", b"secret policy text", b"hf1", b"hf2", b"ix:hidden"):
        assert trace not in lowered
    assert ESEF_HIDDEN_STYLE.encode("utf-8") not in lowered
    assert b"color:red" in data  # unrelated declarations on the same @style survive
    assert b"9 999" in data.replace(b"&#160;", b"\xc2\xa0")  # the displayed value stays
    assert all(r.concept != "ifrs-full:Revenue" for r in records)


def test_continuation_chain_removed() -> None:
    source = FIXTURES / "fixture_continuation.xhtml"
    assert source.exists(), f"missing required fixture {source}"
    data, _ = redact(source)
    assert b"continuedAt" not in data
    assert b"continuationFrom" not in data
    text = all_text(etree.fromstring(data))
    assert "Potsdam, Hauptstrasse 1234" in text


@pytest.mark.parametrize("source", PILOT, ids=lambda p: p.stem)
def test_title_attributes_stripped(source: Path) -> None:
    data, _ = redact_cached(source)
    for el in etree.fromstring(data).iter():
        if isinstance(el.tag, str):
            names = {
                (n if isinstance(n, str) else n.decode("utf-8")).rsplit("}", 1)[-1]
                for n in el.attrib
            }
            assert "title" not in names


@pytest.mark.parametrize("source", PILOT, ids=lambda p: p.stem)
def test_nid_coverage(source: Path) -> None:
    """Every display text node sits in a data-nid span, and every nid is in the map."""
    data, records = redact_cached(source)
    root = etree.fromstring(data)
    by_nid = {r.nid: r for r in records}
    assert len(by_nid) == len(records)
    seen: set[str] = set()
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        if local_name(el.tag) in NO_NID_LOCALNAMES:
            continue
        if any(
            isinstance(a.tag, str) and local_name(a.tag) in NO_NID_LOCALNAMES
            for a in el.iterancestors()
        ):
            continue
        nid = el.get("data-nid")
        if el.text and el.text.strip():
            assert nid is not None, f"unlabelled text {el.text[:40]!r} in <{el.tag}>"
        for child in el:
            assert not (child.tail and child.tail.strip()), "unlabelled tail text"
        if nid is not None:
            seen.add(nid)
            record = by_nid[nid]
            assert record.source_line >= 1
            assert record.byte_offset >= 0
    assert seen == set(by_nid)


@pytest.mark.parametrize("source", PILOT, ids=lambda p: p.stem)
def test_nidmap_not_in_output(source: Path) -> None:
    data, records = redact_cached(source)
    lowered = data.lower()
    for record in records:
        # ix_element and ix_id are not checked. §7 test 7 asserts no concept string survives.
        # `ix_id` values are frequently 3-4 chars ('f-8', 'Tag1') and collide with
        # arbitrary bytes, e.g. 'f-8' inside `encoding='utf-8'`. Those ids are
        # unwrapped out of the document with their ix elements; the hits are noise.
        if record.concept:
            assert record.concept.lower().encode("utf-8") not in lowered


@pytest.mark.parametrize("source", PILOT, ids=lambda p: p.stem)
def test_display_text_preserved(source: Path) -> None:
    """Numeric strings and non-whitespace text are unchanged. Metadata, not content."""
    original = etree.fromstring(source.read_bytes())
    for el in list(original.iter()):
        if is_ix(el) and local_name(el.tag) in {"header", "hidden"}:
            parent = el.getparent()
            if parent is not None:
                parent.remove(el)
    before = all_text(original)
    data, _ = redact_cached(source)
    after = all_text(etree.fromstring(data))
    assert NUMERIC.findall(before) == NUMERIC.findall(after)
    assert before.split() == after.split()
