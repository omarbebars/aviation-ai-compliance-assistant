"""LangGraph pipeline:

scope_check -> plan_queries -> retrieve -> grade -> (requery, max 2) -> follow_refs -> draft
-> verify_citations -> (redraft once if most items fail) -> human_review (checklist only)
-> finalize
"""

import json
from datetime import UTC, datetime
from functools import cache
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel

from compliance_assistant.agent import prompts
from compliance_assistant.guardrails.citations import Citation, verify
from compliance_assistant.ingest.chunk_schema import Chunk
from compliance_assistant.llm.provider import structured
from compliance_assistant.retrieval import ROOT, Retriever
from compliance_assistant.retrieval.fusion import rrf

DOC_LABEL = {"ai_act": "EU AI Act", "easa_cp2": "EASA AI Concept Paper Issue 02",
             "easa_cp3": "EASA AI Concept Paper proposed Issue 03"}
MAX_PLANS = 3  # first plan + 2 requeries
# Domain rule: a checklist for an aviation AI system must start from applicability. Retrieval
# alone tends to miss these (Week 1: Art. 2(2) not in any top 10), so checklists always see them.
# Question mode does not use them, so the golden-set eval still measures retrieval honestly.
SCOPE_ANCHORS = ["ai_act:Art. 2(2)", "ai_act:Art. 6(1)", "ai_act:Annex I Section B point 20",
                 "ai_act:Art. 108 point (1)"]
MIN_RELEVANT = 2
AUDIT_DIR = ROOT / "data" / "audit"


# ---------- structured LLM outputs ----------
class ScopeResult(BaseModel):
    in_scope: bool
    reason: str


class Queries(BaseModel):
    queries: list[str]


class Graded(BaseModel):
    relevant_ids: list[str]


class Item(BaseModel):
    requirement: str
    citations: list[Citation]


class Draft(BaseModel):
    items: list[Item]
    unanswerable: bool


# ---------- state ----------
class State(TypedDict, total=False):
    request: str
    mode: Literal["question", "checklist"]
    refusal: str
    queries: list[str]
    plans: int
    candidates: list[str]
    relevant: list[str]
    context: list[str]
    items: list[dict]
    dropped: list[dict]
    citations_checked: int
    citations_failed: int
    drafts: int
    feedback: str
    review: dict
    result: dict


# ---------- shared data ----------
@cache
def retriever() -> Retriever:
    return Retriever()


@cache
def by_id() -> dict[str, Chunk]:
    return {c.chunk_id: c for c in retriever().chunks}


def passages(ids: list[str]) -> str:
    out = []
    for cid in ids:
        c = by_id()[cid]
        tag = " [PROPOSED, not binding]" if c.proposed else ""
        out.append(f"[{cid}]{tag} {c.title}\n{c.text}")
    return "\n\n".join(out)


# ---------- nodes ----------
def scope_check(s: State) -> State:
    r = structured(ScopeResult, prompts.SCOPE, s["request"])
    return {"refusal": "" if r.in_scope else f"Out of scope: {r.reason}"}


def plan_queries(s: State) -> State:
    user = s["request"]
    if s.get("plans"):
        user += f"\n\nThese queries found too little: {s['queries']}. Use different wording."
    planned = structured(Queries, prompts.PLAN, user).queries
    return {"queries": [s["request"], *planned][:7], "plans": s.get("plans", 0) + 1}


PER_DOC = 8  # EASA papers discuss the AI Act at length and can crowd it out entirely


def retrieve(s: State) -> State:
    r = retriever()
    rankings = [r.search(q, m, 30) for q in s["queries"] for m in ("dense", "bm25")]
    taken: dict[str, int] = {}
    candidates = []
    for c, _ in rrf(rankings):
        if taken.get(c.doc_id, 0) < PER_DOC:
            taken[c.doc_id] = taken.get(c.doc_id, 0) + 1
            candidates.append(c.chunk_id)
    return {"candidates": candidates}


def grade(s: State) -> State:
    user = f"Request:\n{s['request']}\n\nPassages:\n{passages(s['candidates'])}"
    ids = structured(Graded, prompts.GRADE, user).relevant_ids
    return {"relevant": [i for i in s["candidates"] if i in set(ids)]}


def follow_refs(s: State) -> State:
    """Deterministic: add chunks the relevant ones cite, and articles that cite them."""
    chunks = by_id()
    relevant = [chunks[i] for i in s["relevant"]]
    keys = {(c.doc_id, k) for c in relevant for k in (c.section_id, c.parent_id) if k}
    forward, reverse, children = [], [], {}
    for c in chunks.values():
        if any((c.doc_id, r) in keys for r in c.refs):
            reverse.append(c.chunk_id)
        if c.parent_id:
            children.setdefault((c.doc_id, c.parent_id), []).append(c.chunk_id)
    for rel in relevant:
        for ref in rel.refs:
            exact = f"{rel.doc_id}:{ref}"
            # A ref to a whole article/annex ("Annex I") has no chunk of its own: take only its
            # first two parts, or "Annex I" drags in every listed directive.
            forward += [exact] if exact in chunks else children.get((rel.doc_id, ref), [])[:2]
    # ponytail: fixed caps; articles before recitals. Rank by relevance if context gets noisy.
    reverse.sort(key=lambda i: "Recital" in i)
    anchors = [a for a in SCOPE_ANCHORS if a in chunks] if s["mode"] == "checklist" else []
    extra = [i for i in dict.fromkeys(anchors + forward[:6] + reverse[:6]) if i not in s["relevant"]]
    return {"context": s["relevant"] + extra}


def draft(s: State) -> State:
    mode = prompts.CHECKLIST_MODE if s["mode"] == "checklist" else prompts.QUESTION_MODE
    user = f"{mode}\n\nRequest:\n{s['request']}\n\n"
    if s.get("feedback"):
        user += f"Feedback on the previous draft:\n{s['feedback']}\n\n"
    user += f"Passages:\n{passages(s['context'])}"
    d = structured(Draft, prompts.DRAFT, user)
    items = [] if d.unanswerable else [i.model_dump() for i in d.items]
    return {"items": items, "drafts": s.get("drafts", 0) + 1, "feedback": ""}


def verify_citations(s: State) -> State:
    """Deterministic: keep only citations that pass; drop items left with none."""
    retrieved = {i: by_id()[i] for i in s["context"]}
    kept, dropped = [], []
    for it in s["items"]:
        good, reasons = [], []
        for cit in it["citations"]:
            reason = verify(Citation(**cit), retrieved)
            (reasons.append(f"{cit['chunk_id']}: {reason}") if reason else good.append(cit))
        if good:
            kept.append({**it, "citations": good})
        else:
            dropped.append({"requirement": it["requirement"], "reasons": reasons})
    feedback = ""
    if len(dropped) > len(kept):
        feedback = "These items were rejected because their citations failed verification. " \
                   "Copy quotes exactly from the passages.\n" + json.dumps(dropped, indent=1)
    n_cits = sum(len(it["citations"]) for it in s["items"])
    n_bad = n_cits - sum(len(it["citations"]) for it in kept)
    return {"items": kept, "dropped": s.get("dropped", []) + dropped, "feedback": feedback,
            "citations_checked": s.get("citations_checked", 0) + n_cits,
            "citations_failed": s.get("citations_failed", 0) + n_bad}


def human_review(s: State) -> State:
    # Resume with {"decisions": [{"action": "approve"|"reject"|"edit", "text": ..., "comment": ...}]}
    # (one per item, same order) or {"revise": "feedback for a new draft"}.
    review = interrupt({"items": s["items"], "dropped": s.get("dropped", [])})
    return {"review": review, "feedback": review.get("revise", "")}


def finalize(s: State, config) -> State:
    decisions = (s.get("review") or {}).get("decisions") or [{"action": "not reviewed"}] * len(s["items"])
    items = []
    for it, dec in zip(s["items"], decisions, strict=True):
        if dec.get("action") == "reject":
            continue
        cits = []
        for cit in it["citations"]:
            c = by_id()[cit["chunk_id"]]
            cits.append({"source": DOC_LABEL[c.doc_id], "section": c.section_id, "page": c.page,
                         "proposed": c.proposed, "quote": cit["quote"], "chunk_id": c.chunk_id})
        items.append({
            "requirement": dec.get("text") or it["requirement"],
            "proposed": all(c["proposed"] for c in cits),  # rests only on non-binding text
            "citations": cits,
            "review": dec,
        })
    result = {
        "thread_id": config["configurable"]["thread_id"],
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "request": s["request"], "mode": s["mode"], "items": items,
        "dropped_by_verifier": s.get("dropped", []), "queries": s.get("queries", []),
        "disclaimer": "Not legal advice. Requires review by a qualified person.",
    }
    if s["mode"] == "checklist":  # audit trail for reviewed checklists
        AUDIT_DIR.mkdir(parents=True, exist_ok=True)
        (AUDIT_DIR / f"{result['thread_id']}.json").write_text(json.dumps(result, indent=2))
    return {"result": result}


def unanswerable(s: State) -> State:
    if s.get("citations_checked"):  # the LLM answered, but nothing survived verification
        return {"refusal": "No answer could be given with citations that pass verification. "
                           "Rephrase the request or consult the sources directly."}
    return {"refusal": "The indexed documents (EU AI Act, EASA AI Concept Paper Issue 02 and "
                       "proposed Issue 03) do not answer this request."}


# ---------- routing ----------
def after_scope(s: State) -> str:
    return END if s["refusal"] else "plan_queries"


def after_grade(s: State) -> str:
    if len(s["relevant"]) >= MIN_RELEVANT:
        return "follow_refs"
    if s["plans"] < MAX_PLANS:
        return "plan_queries"
    return "follow_refs" if s["relevant"] else "unanswerable"


def after_verify(s: State) -> str:
    if s["feedback"] and s["drafts"] < 2:
        return "draft"
    if not s["items"]:
        return "unanswerable"
    return "human_review" if s["mode"] == "checklist" else "finalize"


def after_review(s: State) -> str:
    return "draft" if "revise" in s["review"] else "finalize"


def build(checkpointer=None):
    g = StateGraph(State)
    for name, fn in [("scope_check", scope_check), ("plan_queries", plan_queries),
                     ("retrieve", retrieve), ("grade", grade), ("follow_refs", follow_refs),
                     ("draft", draft), ("verify_citations", verify_citations),
                     ("human_review", human_review), ("finalize", finalize),
                     ("unanswerable", unanswerable)]:
        g.add_node(name, fn)
    g.add_edge(START, "scope_check")
    g.add_conditional_edges("scope_check", after_scope, ["plan_queries", END])
    g.add_edge("plan_queries", "retrieve")
    g.add_edge("retrieve", "grade")
    g.add_conditional_edges("grade", after_grade, ["follow_refs", "plan_queries", "unanswerable"])
    g.add_edge("follow_refs", "draft")
    g.add_edge("draft", "verify_citations")
    g.add_conditional_edges("verify_citations", after_verify,
                            ["draft", "unanswerable", "human_review", "finalize"])
    g.add_conditional_edges("human_review", after_review, ["draft", "finalize"])
    g.add_edge("finalize", END)
    g.add_edge("unanswerable", END)
    return g.compile(checkpointer=checkpointer)
