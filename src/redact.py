"""iXBRL XHTML -> plain XHTML + nid map. Implements EVAL.md 4.1 and 4.2.

Element and attribute inventory verified against Inline XBRL 1.1, Table 1 and the
normative "XML representation summary" of each element (sections 4, 6, 7, 10-13, 15).
Hidden-section mechanics verified against ESEF Reporting Manual Guidance 2.4.1.
"""

from __future__ import annotations

import re
import sqlite3
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from lxml import etree

DB_PATH = Path("data/corpus.sqlite")
NIDMAP_PATH = Path("data/nidmap.sqlite")
REDACTED_DIR = Path("data/redacted")
G2_PATH = Path("reports/G2.md")

IX_NS = "http://www.xbrl.org/2013/inlineXBRL"
XHTML_NS = "http://www.w3.org/1999/xhtml"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
XML_NS = "http://www.w3.org/XML/1998/namespace"

# Inline XBRL 1.1 Table 1. Complete: 14 elements.
IX_REMOVE_SUBTREE = frozenset({"header", "hidden", "references", "resources", "relationship"})
IX_UNWRAP = frozenset(
    {"continuation", "denominator", "exclude", "footnote", "fraction", "nonFraction",
     "nonNumeric", "numerator", "tuple"}
)
IX_ELEMENTS = IX_REMOVE_SUBTREE | IX_UNWRAP

# Union of the normative per-element attribute summaries, plus `continuationFrom`, which
# appears only in the spec's stale summary index (Table 2) and nowhere in the normative
# element summaries. Stripped anyway: a superset costs nothing.
IX_ATTRIBUTES = frozenset(
    {"arcrole", "contextRef", "continuationFrom", "continuedAt", "decimals", "escape",
     "footnoteRole", "format", "fromRefs", "id", "linkRole", "name", "order", "precision",
     "scale", "sign", "target", "title", "toRefs", "tupleID", "tupleRef", "unitRef"}
)

# ESEF Reporting Manual Guidance 2.4.1: the visible counterpart of a fact in ix:hidden
# carries this non-inherited custom style property, whose value is that fact's @id.
ESEF_HIDDEN_STYLE = "-esef-ix-hidden"

# Elements whose text is not display content and must not receive a nid.
NO_NID_LOCALNAMES = frozenset({"head", "title", "style", "script", "meta", "link", "base"})

# G2a. Tokens that cannot occur in prose. Whole byte stream, case-insensitive.
LEAK_TOKENS: tuple[str, ...] = (
    "ifrs-full:",
    "xbrli:",
    "xbrldi:",
    "ix:",
    ESEF_HIDDEN_STYLE,
    "xbrl.ifrs.org",
    "www.xbrl.org/2013/inlineXBRL",
    "xbrl.org/2003/instance",
    "data-nid-map",
)

NIDMAP_DDL = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS nid (
    lei         TEXT NOT NULL,
    nid         TEXT NOT NULL,
    ix_element  TEXT,             -- innermost enclosing ix fact element local name; NULL if none
    ix_id       TEXT,             -- that element's original @id; NULL if absent
    concept     TEXT,             -- that element's original @name QName; NULL if untagged text
    source_line INTEGER NOT NULL, -- 1-based line in the ORIGINAL file (lxml sourceline)
    byte_offset INTEGER NOT NULL, -- byte offset of the first byte of source_line, original file
    PRIMARY KEY (lei, nid)
);
CREATE INDEX IF NOT EXISTS ix_nid_concept ON nid(concept);
"""


@dataclass(frozen=True)
class NidRecord:
    nid: str
    ix_element: str | None
    ix_id: str | None
    concept: str | None
    source_line: int
    byte_offset: int


def local_name(tag: object) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def is_ix(el: etree._Element) -> bool:
    return isinstance(el.tag, str) and el.tag.startswith("{" + IX_NS + "}")


def line_offsets(data: bytes) -> list[int]:
    """Byte offset of the first byte of each 1-based line. Index 0 is unused."""
    offsets = [0, 0]
    for i, byte in enumerate(data):
        if byte == 0x0A:
            offsets.append(i + 1)
    return offsets


def _unwrap(el: etree._Element) -> None:
    """Replace el by its own text and children, preserving surrounding text exactly."""
    parent = el.getparent()
    if parent is None:
        return
    idx = parent.index(el)

    def push_text(text: str, at: int) -> None:
        if at == 0:
            parent.text = (parent.text or "") + text
        else:
            sib = parent[at - 1]
            sib.tail = (sib.tail or "") + text

    if el.text:
        push_text(el.text, idx)
    children = list(el)
    for offset, child in enumerate(children):
        parent.insert(idx + offset, child)
    if el.tail:
        if children:
            last = children[-1]
            last.tail = (last.tail or "") + el.tail
        else:
            push_text(el.tail, idx)
    parent.remove(el)


def _drop_subtree(el: etree._Element) -> None:
    """Delete el and everything under it, keeping only its tail text."""
    parent = el.getparent()
    if parent is None:
        return
    if el.tail:
        idx = parent.index(el)
        if idx == 0:
            parent.text = (parent.text or "") + el.tail
        else:
            parent[idx - 1].tail = (parent[idx - 1].tail or "") + el.tail
    parent.remove(el)


def enclosing_fact(el: etree._Element) -> etree._Element | None:
    """Nearest ancestor-or-self ix element carrying an @name (a fact), else None."""
    node: etree._Element | None = el
    while node is not None:
        if is_ix(node) and node.get("name") is not None:
            return node
        node = node.getparent()
    return None


def _wrappable(el: etree._Element) -> bool:
    if not isinstance(el.tag, str):
        return False
    if local_name(el.tag) in NO_NID_LOCALNAMES:
        return False
    for anc in el.iterancestors():
        if isinstance(anc.tag, str) and local_name(anc.tag) in NO_NID_LOCALNAMES:
            return False
    return True


def inject_nids(
    root: etree._Element, offsets: Sequence[int], start: int = 1
) -> list[NidRecord]:
    """Wrap every non-whitespace display text node in <span data-nid>.

    Uniform wrapping rather than annotating leaf elements: a <td> holding two facts, or
    text split by an inline <b>, has more text nodes than leaf elements, so annotating
    elements cannot be 1:1 with facts. Wrapping adds no text and no display change.
    """
    records: list[NidRecord] = []
    counter = start
    for el in list(root.iter()):
        if not _wrappable(el):
            continue
        targets: list[tuple[etree._Element | None, str]] = []
        if el.text and el.text.strip():
            targets.append((None, el.text))
        for child in list(el):
            if child.tail and child.tail.strip():
                targets.append((child, child.tail))
        for anchor, text in targets:
            fact = enclosing_fact(el)
            span = etree.SubElement(el, "{%s}span" % XHTML_NS)
            span.text = text
            span.set("data-nid", f"n{counter:06d}")
            el.remove(span)
            if anchor is None:
                el.insert(0, span)
                el.text = None
            else:
                anchor.addnext(span)
                anchor.tail = None
            raw_line = el.sourceline
            line = raw_line if isinstance(raw_line, int) and raw_line >= 1 else 1
            records.append(
                NidRecord(
                    nid=f"n{counter:06d}",
                    ix_element=None if fact is None else local_name(fact.tag),
                    ix_id=None if fact is None else fact.get("id"),
                    concept=None if fact is None else fact.get("name"),
                    source_line=line,
                    byte_offset=offsets[line] if line < len(offsets) else 0,
                )
            )
            counter += 1
    return records


def _strip_style_declaration(value: str) -> str:
    """Remove any -esef-ix-hidden declaration; the pointer leaks a hidden fact's @id."""
    kept = [d for d in value.split(";") if ESEF_HIDDEN_STYLE not in d.lower()]
    return ";".join(d for d in kept if d.strip())


def strip(root: etree._Element) -> None:
    """Remove every leakage channel enumerated in EVAL.md 4.1. Display text untouched."""
    for el in list(root.iter()):
        if is_ix(el) and local_name(el.tag) in IX_REMOVE_SUBTREE:
            _drop_subtree(el)

    for el in list(root.iter()):
        if is_ix(el):
            _unwrap(el)

    for node in list(root.iter()):
        if isinstance(node, (etree._Comment, etree._ProcessingInstruction)):
            _drop_subtree(node)

    for el in list(root.iter()):
        if not isinstance(el.tag, str):
            continue
        if local_name(el.tag) in {"script", "base"}:
            _drop_subtree(el)

    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        for key in list(el.attrib):
            name = key if isinstance(key, str) else key.decode("utf-8")
            bare = name.rsplit("}", 1)[-1]
            if name.startswith("{" + IX_NS + "}") or name.startswith("{" + XSI_NS + "}"):
                del el.attrib[key]
            elif name in {"title", ESEF_HIDDEN_STYLE}:
                del el.attrib[key]
            elif name == "version" and el is root:
                del el.attrib[key]
            elif name == "style":
                raw = el.attrib[key]
                cleaned = _strip_style_declaration(
                    raw if isinstance(raw, str) else raw.decode("utf-8")
                )
                if cleaned:
                    el.attrib[key] = cleaned
                else:
                    del el.attrib[key]
            elif bare in IX_ATTRIBUTES and name.startswith("{"):
                del el.attrib[key]

    for el in root.iter():
        if isinstance(el.tag, str) and local_name(el.tag) == "style" and el.text:
            # Not re.sub: [^;{}]* backtracks quadratically over a delimiter-free base64
            # font payload (measured: 27 s at 107 kB, ~16 h at 5 MB). Substring guard
            # first, then an O(n) split.
            if ESEF_HIDDEN_STYLE in el.text.lower():
                kept = [
                    d for d in el.text.split(";") if ESEF_HIDDEN_STYLE not in d.lower()
                ]
                el.text = ";".join(kept)

    etree.cleanup_namespaces(root)


def redact(source: Path) -> tuple[bytes, list[NidRecord]]:
    data = source.read_bytes()
    offsets = line_offsets(data)
    root = etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False))
    for el in list(root.iter()):
        if is_ix(el) and local_name(el.tag) in IX_REMOVE_SUBTREE:
            _drop_subtree(el)
    records = inject_nids(root, offsets)
    strip(root)
    return etree.tostring(root, xml_declaration=True, encoding="utf-8"), records


def machine_readable_projection(data: bytes) -> bytes:
    """Everything a reader does not see: names, attributes, head, style, comments.

    G2b runs the six gold local names over these bytes. Body text nodes are excluded
    because IAS 1 line labels are the concept names (EVAL.md 4.2).
    """
    root = etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False))
    parts: list[str] = []
    for node in root.iter():
        if isinstance(node, (etree._Comment, etree._ProcessingInstruction)):
            parts.append(str(node.text or ""))
            continue
        if not isinstance(node.tag, str):
            continue
        parts.append(node.tag)
        for name, value in node.attrib.items():
            parts.append(str(name))
            if local_name(name) != "href":
                # Same base64 exclusion as the <style> branch. pdf2htmlEX embeds
                # images as `src="data:image/png;base64,…"`, here 1.24 MB in one
                # attribute; base64 collides with the 6-letter concept names at
                # ~1e-9 per position (measured), so one such attribute is enough
                # to produce a spurious hit.
                parts.append(re.sub(r"[A-Za-z0-9+/=]{200,}", "", str(value)))
        if local_name(node.tag) in NO_NID_LOCALNAMES and node.text:
            # Two passes. The url() form catches well-formed data URIs; the second
            # drops any long delimiter-free base64 run, which pdf2htmlEX emits outside
            # url() as well. Base64 collides with the 6-letter concept names at ~1e-9
            # per position (measured), which at 12 MB is ~1 spurious hit per document.
            text = re.sub(r"url\(\s*['\"]?data:[^)]*\)", "url()", node.text)
            parts.append(re.sub(r"[A-Za-z0-9+/=]{200,}", "", text))
        for anc in node.iterancestors():
            if isinstance(anc.tag, str) and local_name(anc.tag) == "head":
                # Elements in NO_NID_LOCALNAMES (style, script, etc.) inside <head>
                # are already filtered and appended above; do not append raw text again.
                if node.text and local_name(node.tag) not in NO_NID_LOCALNAMES:
                    parts.append(node.text)
                break
    return "\n".join(parts).encode("utf-8")


def token_leaks(data: bytes) -> list[tuple[str, int]]:
    """G2a. Whole byte stream, case-insensitive. Returns (token, byte offset) per hit."""
    haystack = data.lower()
    hits: list[tuple[str, int]] = []
    for token in LEAK_TOKENS:
        needle = token.lower().encode("utf-8")
        start = 0
        while True:
            found = haystack.find(needle, start)
            if found < 0:
                break
            hits.append((token, found))
            start = found + 1
    return hits


def concept_leaks(data: bytes, local_names: Sequence[str]) -> list[tuple[str, int]]:
    """G2b. Six gold local names over the machine-readable projection, case-insensitive."""
    projection = machine_readable_projection(data).lower()
    hits: list[tuple[str, int]] = []
    for name in local_names:
        needle = name.lower().encode("utf-8")
        start = 0
        while True:
            found = projection.find(needle, start)
            if found < 0:
                break
            hits.append((name, found))
            start = found + 1
    return hits


def open_nidmap(path: Path = NIDMAP_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(NIDMAP_DDL)
    return conn


def write_nidmap(conn: sqlite3.Connection, lei: str, records: Sequence[NidRecord]) -> None:
    conn.execute("DELETE FROM nid WHERE lei = ?", (lei,))
    conn.executemany(
        "INSERT INTO nid (lei, nid, ix_element, ix_id, concept, source_line, byte_offset) "
        "VALUES (?,?,?,?,?,?,?)",
        [
            (lei, r.nid, r.ix_element, r.ix_id, r.concept, r.source_line, r.byte_offset)
            for r in records
        ],
    )
    conn.commit()


def gold_local_names(conn: sqlite3.Connection) -> list[str]:
    """The six local names, read from SCHEMA.md's implementation, not retyped here."""
    from src.pilot_coverage import FIELDS

    return [spec.local_name for spec in FIELDS]


def pilot_documents(conn: sqlite3.Connection) -> Iterator[tuple[str, Path]]:
    for row in conn.execute("SELECT lei, xhtml_path FROM filing ORDER BY lei"):
        yield str(row["lei"]), Path(str(row["xhtml_path"]))


def main(argv: Sequence[str]) -> int:
    del argv
    corpus = sqlite3.connect(DB_PATH)
    corpus.row_factory = sqlite3.Row
    nidmap = open_nidmap()
    REDACTED_DIR.mkdir(parents=True, exist_ok=True)
    names = gold_local_names(corpus)
    failures: list[str] = []
    count = 0
    try:
        for lei, source in pilot_documents(corpus):
            data, records = redact(source)
            (REDACTED_DIR / f"{lei}.xhtml").write_bytes(data)
            write_nidmap(nidmap, lei, records)
            count += 1
            for token, offset in token_leaks(data):
                failures.append(f"{lei} G2a token={token!r} byte_offset={offset}")
            for name, offset in concept_leaks(data, names):
                failures.append(f"{lei} G2b concept={name!r} projection_offset={offset}")
    finally:
        corpus.close()
        nidmap.close()
    verdict = "VOID" if count < 20 else ("PASS" if not failures else "FAIL")
    G2_PATH.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# G2 — leakage assertion",
        "",
        f"Documents redacted: {count} | assertion: G2a (byte stream) + G2b (projection)",
        f"**{verdict}**",
        "",
    ]
    if verdict == "VOID":
        lines.append("VOID, not failed: the assertion ran over fewer than all 20 pilot documents.")
    lines += ["", "## Failures", ""] + ([f"- {f}" for f in failures] or ["None."])
    G2_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"PASS": 0, "FAIL": 1, "VOID": 2}[verdict]


if __name__ == "__main__":
    sys.exit(main(sys.argv))