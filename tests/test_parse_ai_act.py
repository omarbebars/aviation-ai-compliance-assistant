from collections import Counter
from pathlib import Path

import pytest

from compliance_assistant.ingest.parse_ai_act import find_refs, parse

SRC = Path(__file__).resolve().parents[1] / "data" / "raw" / "ai_act.html"


def test_find_refs():
    text = "only Article 6(1), Articles 102 to 104 and Article 112 apply; see Annex III."
    assert find_refs(text, set()) == [
        "Art. 6(1)", "Art. 102", "Art. 103", "Art. 104", "Art. 112", "Annex III"
    ]
    assert find_refs("as set out in Article 10", {"Art. 10"}) == []


@pytest.fixture(scope="module")
def chunks():
    if not SRC.exists():
        pytest.skip("run scripts/download_sources.py first")
    return {c.section_id: c for c in parse(SRC)}


def test_ids_unique_and_counts(chunks):
    ids = [c.section_id for c in parse(SRC)]
    assert not [k for k, v in Counter(ids).items() if v > 1]
    assert sum(k.startswith("Recital ") for k in chunks) == 180


def test_paragraph_chunk(chunks):
    c = chunks["Art. 10(2)"]
    assert c.parent_id == "Art. 10" and c.title == "Article 10: Data and data governance"
    assert c.text.startswith("2. Training, validation and testing data sets")


def test_aviation_scope_chain(chunks):
    # Art. 2(2): Annex I Section B products get only Art. 6(1), 102-109, 112.
    assert {"Art. 6(1)", "Annex I", "Art. 108", "Art. 112"} <= set(chunks["Art. 2(2)"].refs)
    assert "2018/1139" in chunks["Annex I Section B point 20"].text
    # Amending article: inserted paragraphs of Reg. 2018/1139 must not become "Art. 108(3)".
    assert "Art. 108(3)" not in chunks
    assert "Article 17" in chunks["Art. 108 point (1)"].text


def test_split_annex_ids(chunks):
    assert {"Art. 3 point (1)", "Annex III point 1", "Annex VII point 3.1", "Annex X point 1(a)"} \
        <= set(chunks)
