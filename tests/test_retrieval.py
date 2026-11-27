from compliance_assistant.ingest.chunk_schema import Chunk
from compliance_assistant.retrieval.bm25 import BM25, tokenize
from compliance_assistant.retrieval.fusion import rrf


def chunk(sid: str, text: str = "") -> Chunk:
    return Chunk(doc_id="t", doc_version="v", section_id=sid, title="", page=None,
                 parent_id=None, text=text)


def test_rrf_rewards_agreement():
    a, b, c = chunk("A"), chunk("B"), chunk("C")
    fused = rrf([[(a, 9), (b, 8)], [(b, 0.9), (c, 0.8)]])
    assert [x.section_id for x, _ in fused] == ["B", "A", "C"]  # B is in both lists


def test_tokenize_keeps_objective_ids():
    assert tokenize("See Objective SU-LM-14 and Art. 10(2)") == \
        ["see", "objective", "su-lm-14", "and", "art", "10", "2"]


def test_bm25_exact_id_lookup():
    docs = [chunk("Objective DA-01", "learning assurance plan"), chunk("X", "unrelated text"),
            chunk("Y", "more filler"), chunk("Z", "filler again")]
    assert BM25(docs).search("DA-01", k=1)[0][0].section_id == "Objective DA-01"
