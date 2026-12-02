"""Agent graph paths with a fake LLM and fake retriever: offline, free, deterministic."""

import json

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from compliance_assistant.agent import graph as g
from compliance_assistant.ingest.chunk_schema import Chunk

ART_2_2 = Chunk(doc_id="ai_act", doc_version="v", section_id="Art. 2(2)", title="Article 2: Scope",
                page=None, parent_id="Art. 2", refs=["Art. 6(1)"],
                text="2. For AI systems classified as high-risk AI systems in accordance with "
                     "Article 6(1) ... only Article 6(1), Articles 102 to 109 and Article 112 apply.")
ART_6_1 = Chunk(doc_id="ai_act", doc_version="v", section_id="Art. 6(1)", title="Article 6",
                page=None, parent_id="Art. 6", text="1. that AI system shall be considered to be "
                "high-risk where both of the following conditions are fulfilled")
CP3 = Chunk(doc_id="easa_cp3", doc_version="v", section_id="Objective MI-01", title="t", page=126,
            parent_id="C.4.4.1", proposed=True, text="Objective MI-01: the syntax of the spoken "
            "procedural language should be designed so that it can be learned")
CHUNKS = [ART_2_2, ART_6_1, CP3]

GOOD = {"requirement": "Only some AI Act articles apply to Annex I Section B products.",
        "citations": [{"chunk_id": "ai_act:Art. 2(2)",
                       "quote": "only Article 6(1), Articles 102 to 109 and Article 112 apply"}]}
FAKE = {"requirement": "Annual EASA audit of training data.",
        "citations": [{"chunk_id": "ai_act:Art. 10(7)", "quote": "data sets shall be audited annually"}]}
PROPOSED = {"requirement": "Spoken language syntax should be easy to learn (proposed).",
            "citations": [{"chunk_id": "easa_cp3:Objective MI-01",
                           "quote": "spoken procedural language should be designed"}]}


class FakeRetriever:
    chunks = CHUNKS

    def search(self, query, mode="hybrid", k=10):
        return [(c, 1.0) for c in CHUNKS[:k]]


@pytest.fixture
def run(monkeypatch, tmp_path):
    """Returns run(request, mode, in_scope, relevant, drafts) -> (graph, config, output)."""
    monkeypatch.setattr(g, "retriever", lambda: FakeRetriever())
    monkeypatch.setattr(g, "AUDIT_DIR", tmp_path)
    g.by_id.cache_clear()
    calls = {"draft": 0}

    def make(request, mode="question", in_scope=True, relevant=None, drafts=None):
        drafts = drafts or [[GOOD]]

        def fake_structured(schema, system, user):
            if schema is g.ScopeResult:
                return g.ScopeResult(in_scope=in_scope, reason="test")
            if schema is g.Queries:
                return g.Queries(queries=["q"])
            if schema is g.Graded:
                ids = [c.chunk_id for c in CHUNKS] if relevant is None else relevant
                return g.Graded(relevant_ids=ids)
            items = drafts[min(calls["draft"], len(drafts) - 1)]
            calls["draft"] += 1
            return g.Draft(items=items, unanswerable=not items)

        monkeypatch.setattr(g, "structured", fake_structured)
        graph = g.build(InMemorySaver())
        config = {"configurable": {"thread_id": "t1"}}
        return graph, config, graph.invoke({"request": request, "mode": mode}, config)

    yield make, calls
    g.by_id.cache_clear()


def test_out_of_scope_is_refused(run):
    make, calls = run
    _, _, out = make("banana bread recipe", in_scope=False)
    assert out["refusal"].startswith("Out of scope") and "result" not in out
    assert calls["draft"] == 0


def test_fabricated_citation_is_dropped(run):
    make, _ = run
    _, _, out = make("question", drafts=[[GOOD, FAKE]])
    items = out["result"]["items"]
    assert [i["requirement"] for i in items] == [GOOD["requirement"]]
    assert "not retrieved" in out["result"]["dropped_by_verifier"][0]["reasons"][0]


def test_mostly_failing_draft_is_redrafted_once(run):
    make, calls = run
    _, _, out = make("question", drafts=[[FAKE], [GOOD]])
    assert calls["draft"] == 2 and len(out["result"]["items"]) == 1


def test_nothing_relevant_after_requeries_is_unanswerable(run):
    make, calls = run
    _, _, out = make("What does DO-178C require?", relevant=[])
    assert "do not answer" in out["refusal"] and calls["draft"] == 0


def test_drafter_unanswerable_flag_wins_over_items(run, monkeypatch):
    make, _ = run
    make("warm up fixture patches")  # installs fake retriever and audit dir

    def unanswerable_draft(schema, system, user):
        if schema is g.Draft:  # items present, but the drafter says the sources do not answer
            return g.Draft(items=[g.Item(**GOOD)], unanswerable=True)
        return {g.ScopeResult: g.ScopeResult(in_scope=True, reason=""),
                g.Queries: g.Queries(queries=["q"]),
                g.Graded: g.Graded(relevant_ids=[c.chunk_id for c in CHUNKS])}[schema]

    monkeypatch.setattr(g, "structured", unanswerable_draft)
    out = g.build(InMemorySaver()).invoke({"request": "What does the FAA require?",
                                           "mode": "question"},
                                          {"configurable": {"thread_id": "t2"}})
    assert "do not answer" in out["refusal"] and "result" not in out


def test_proposed_flag_only_when_all_citations_proposed(run):
    make, _ = run
    _, _, out = make("question", drafts=[[GOOD, PROPOSED]])
    assert [i["proposed"] for i in out["result"]["items"]] == [False, True]


def test_checklist_review_revise_then_decide_with_audit_trail(run, tmp_path):
    make, calls = run
    graph, config, out = make("runway detector", mode="checklist", drafts=[[GOOD, PROPOSED]])
    assert len(out["__interrupt__"][0].value["items"]) == 2  # paused for review

    out = graph.invoke(Command(resume={"revise": "be more specific"}), config)
    assert calls["draft"] == 2 and "__interrupt__" in out  # redrafted, paused again

    out = graph.invoke(Command(resume={"decisions": [
        {"action": "edit", "text": "Edited requirement", "comment": "clearer"},
        {"action": "reject", "comment": "not relevant for Level 1"},
    ]}), config)
    items = out["result"]["items"]
    assert [i["requirement"] for i in items] == ["Edited requirement"]
    audit = json.loads((tmp_path / "t1.json").read_text())
    assert audit["items"][0]["review"]["comment"] == "clearer"
