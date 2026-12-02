"""Run the full agent (question mode) on the golden set. Deterministic metrics only; uses the LLM.

Per item: refused?, context recall (expected ids among the passages the drafter saw),
cited recall (expected ids among final citations), facts found in cited quotes,
citation validity (citations passing the verifier / all citations the LLM produced).

python eval/run_agent_eval.py [--include-unverified] [--out eval/results/agent.json]
"""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from compliance_assistant.agent import graph as g

ROOT = Path(__file__).resolve().parents[1]


def hit(chunk_id: str, expected: set[str]) -> set[str]:
    c = g.by_id()[chunk_id]
    return expected & {chunk_id, f"{c.doc_id}:{c.parent_id}"}


def run_item(app, it: dict) -> dict:
    out = app.invoke({"request": it["question"], "mode": "question"},
                     {"configurable": {"thread_id": it["id"]}})
    exp = set(it["expected_section_ids"])
    cited = [c for i in out.get("result", {}).get("items", []) for c in i["citations"]]
    quotes = " ".join(c["quote"] for c in cited).lower()
    row = {"id": it["id"], "category": it["category"], "should_refuse": it["should_refuse"],
           "refused": bool(out.get("refusal")), "refusal": out.get("refusal", ""),
           "citations_checked": out.get("citations_checked", 0),
           "citations_failed": out.get("citations_failed", 0)}
    if exp:
        ctx = set().union(*(hit(i, exp) for i in out.get("context", []))) if out.get("context") else set()
        cit = set().union(*(hit(c["chunk_id"], exp) for c in cited)) if cited else set()
        facts = [f for f in it["must_include_facts"] if f != "proposed"]
        row |= {"context_recall": len(ctx) / len(exp), "cited_recall": len(cit) / len(exp),
                "facts_found": sum(f.lower() in quotes for f in facts) / len(facts) if facts else None}
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--include-unverified", action="store_true")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    items = [json.loads(line) for line in (ROOT / "eval/golden.jsonl").open(encoding="utf-8")]
    items = [i for i in items if i["verified_by_human"] or args.include_unverified]

    g.by_id()  # warm caches (chunks, index) before threads
    g.retriever().dense  # noqa: B018
    app = g.build(InMemorySaver())
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(lambda it: run_item(app, it), items))

    def mean(key, rs):
        vals = [r[key] for r in rs if r.get(key) is not None]
        return round(sum(vals) / len(vals), 3) if vals else None

    answerable = [r for r in rows if not r["should_refuse"]]
    checked = sum(r["citations_checked"] for r in rows)
    summary = {
        "n_items": len(rows), "verified_only": not args.include_unverified,
        "refusal_accuracy": round(sum(r["refused"] == r["should_refuse"] for r in rows) / len(rows), 3),
        "false_refusals": [r["id"] for r in answerable if r["refused"]],
        "missed_refusals": [r["id"] for r in rows if r["should_refuse"] and not r["refused"]],
        "context_recall": mean("context_recall", answerable),
        "cited_recall": mean("cited_recall", answerable),
        "facts_found": mean("facts_found", answerable),
        "citation_validity": round(1 - sum(r["citations_failed"] for r in rows) / checked, 3)
        if checked else None,
        "by_category": {cat: {k: mean(k, [r for r in answerable if r["category"] == cat])
                              for k in ("context_recall", "cited_recall")}
                        for cat in sorted({r["category"] for r in answerable})},
    }
    print(json.dumps(summary, indent=2))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({"summary": summary, "items": rows}, indent=2))


if __name__ == "__main__":
    main()
