"""Check every chunk against the raw sources, independently of the parsers' own logic.

Replaces a manual 20-chunk spot check: ids must match the text they label, text must
exist verbatim in the source, and PDF chunks must sit on their reported page.
"""

import re
from pathlib import Path

import pymupdf
import pytest
from bs4 import BeautifulSoup

from compliance_assistant.ingest.chunk_schema import read_jsonl

ROOT = Path(__file__).resolve().parents[1]
CHUNKS = ROOT / "data" / "processed" / "chunks.jsonl"
PDFS = {"easa_cp2": "easa_cp_issue2.pdf", "easa_cp3": "easa_cp_issue3_proposed.pdf"}


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip().lower()


@pytest.fixture(scope="module")
def chunks():
    if not CHUNKS.exists():
        pytest.skip("run python -m compliance_assistant.ingest first")
    return read_jsonl(CHUNKS)


def test_ai_act_text_is_verbatim_in_html(chunks):
    html = norm(BeautifulSoup((ROOT / "data/raw/ai_act.html").read_bytes(), "lxml").get_text(" "))
    bad = [c.section_id for c in chunks if c.doc_id == "ai_act" and norm(c.text) not in html]
    assert not bad, bad[:10]


def test_ai_act_ids_match_text_labels(chunks):
    bad = []
    for c in chunks:
        if c.doc_id != "ai_act":
            continue
        # paragraph "Art. 10(2)" -> "2. ...", numbered point "Annex VII point 3.1" -> "3.1. ..."
        if m := (re.fullmatch(r"Art\. \d+\((\d+)\)", c.section_id)
                 or re.search(r"point (\d+(?:\.\d+)*)$", c.section_id)):
            ok = c.text.startswith(f"{m.group(1)}.")
        elif m := re.search(r"point (?:\d+)?(\([a-z0-9]+\))$", c.section_id):  # "(a) ..."
            ok = c.text.startswith(m.group(1))
        elif m := re.fullmatch(r"Recital (\d+)", c.section_id):
            ok = c.text.startswith(f"({m.group(1)})")
        else:
            continue
        if not ok:
            bad.append((c.section_id, c.text[:40]))
    assert not bad, bad[:10]


@pytest.mark.parametrize("doc_id", PDFS)
def test_pdf_chunks_on_reported_page(chunks, doc_id):
    pdf = ROOT / "data/raw" / PDFS[doc_id]
    pages = [norm(p.get_text()) for p in pymupdf.open(pdf)]
    bad = []
    for c in chunks:
        if c.doc_id != doc_id:
            continue
        lead = " ".join(norm(c.text).split()[:6])
        # Text may start at the bottom of the reported page and continue on the next one.
        if lead not in pages[c.page - 1] and lead not in pages[c.page - 1] + " " + pages[c.page]:
            bad.append((c.section_id, c.page))
    # ponytail: tolerance for PDF extraction quirks (hyphenation, glyphs); tighten if it grows
    assert len(bad) <= 0.01 * sum(c.doc_id == doc_id for c in chunks), bad[:10]


def test_easa_objective_ids_match_text(chunks):
    bad = [
        c.section_id for c in chunks
        if c.doc_id in PDFS and c.section_id.startswith(("Objective ", "MOC "))
        and not re.match(
            rf"(Objective|Anticipated MOC)\s+{re.escape(c.section_id.split(' ', 1)[1])}\b", c.text
        )
    ]
    assert not bad, bad[:10]
