from compliance_assistant.guardrails.citations import Citation, verify
from compliance_assistant.ingest.chunk_schema import Chunk

ART_10_3 = Chunk(
    doc_id="ai_act", doc_version="v", section_id="Art. 10(3)", title="Article 10", page=None,
    parent_id="Art. 10",
    text="3. Training, validation and testing data sets shall be relevant, sufficiently "
         "representative, and to the best extent possible, free of errors and complete in view "
         "of the intended purpose.",
)
RETRIEVED = {ART_10_3.chunk_id: ART_10_3}


def check(chunk_id: str, quote: str) -> str | None:
    return verify(Citation(chunk_id=chunk_id, quote=quote), RETRIEVED)


def test_valid_citation_passes():
    assert check("ai_act:Art. 10(3)", "sufficiently representative, and to the best extent possible") is None


def test_whitespace_case_and_curly_quotes_are_normalised():
    assert check("ai_act:Art. 10(3)", "Free of errors  and\ncomplete in view of the intended purpose") is None
    curly = Chunk(**{**ART_10_3.model_dump(), "text": "the term ‘AI system’ means a machine"})
    assert verify(Citation(chunk_id=curly.chunk_id, quote="the term 'AI system' means"),
                  {curly.chunk_id: curly}) is None


def test_citation_to_chunk_not_retrieved_fails():
    # Real article, but not in the retrieved set: the model cannot have read it.
    assert "not retrieved" in check("ai_act:Art. 10(2)", "data governance and management practices")


def test_fabricated_section_fails():
    assert "not retrieved" in check("ai_act:Art. 10(7)", "sufficiently representative")


def test_fabricated_quote_fails():
    assert "not found" in check("ai_act:Art. 10(3)", "data sets shall be audited annually by EASA")


def test_misquote_one_word_changed_fails():
    assert "not found" in check("ai_act:Art. 10(3)", "sufficiently representative, and to the full extent possible")


def test_trivially_short_quote_fails():
    assert "too short" in check("ai_act:Art. 10(3)", "shall be")


def test_pasting_a_whole_paragraph_fails():
    long = Chunk(**{**ART_10_3.model_dump(), "text": " ".join(f"word{i}" for i in range(120))})
    quote = " ".join(f"word{i}" for i in range(101))
    assert "too long" in verify(Citation(chunk_id=long.chunk_id, quote=quote), {long.chunk_id: long})
