"""Run the agent from the terminal.

python -m compliance_assistant.agent "What does the AI Act require for data governance?"
python -m compliance_assistant.agent --checklist "Camera-based runway detection ..." [--auto-approve]
"""

import argparse
import json
import uuid

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from compliance_assistant.agent.graph import build
from compliance_assistant.retrieval import ROOT


def show(result: dict) -> None:
    for n, it in enumerate(result["items"], 1):
        flag = " [PROPOSED]" if it["proposed"] else ""
        print(f"\n{n}. {it['requirement']}{flag}")
        for c in it["citations"]:
            page = f", p. {c['page']}" if c["page"] else ""
            print(f"   - {c['source']}, {c['section']}{page}: \"{c['quote']}\"")
    if result["dropped_by_verifier"]:
        print(f"\n({len(result['dropped_by_verifier'])} item(s) dropped: citations failed verification)")
    print(f"\n{result['disclaimer']}")


def ask_review(items: list[dict]) -> dict:
    decisions = []
    for n, it in enumerate(items, 1):
        print(f"\n{n}. {it['requirement']}")
        for c in it["citations"]:
            print(f"   - {c['chunk_id']}: \"{c['quote']}\"")
        a = input("   [a]pprove / [r]eject / [e]dit? ").strip().lower()[:1] or "a"
        action = {"a": "approve", "r": "reject", "e": "edit"}.get(a, "approve")
        text = input("   New text: ") if action == "edit" else None
        decisions.append({"action": action, "text": text, "comment": input("   Comment: ")})
    return {"decisions": decisions}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("request")
    ap.add_argument("--checklist", action="store_true")
    ap.add_argument("--auto-approve", action="store_true")
    ap.add_argument("--thread-id", default=None)
    args = ap.parse_args()

    config = {"configurable": {"thread_id": args.thread_id or uuid.uuid4().hex[:12]}}
    with SqliteSaver.from_conn_string(str(ROOT / "data" / "checkpoints.sqlite")) as saver:
        graph = build(saver)
        mode = "checklist" if args.checklist else "question"
        out = graph.invoke({"request": args.request, "mode": mode}, config)
        while "__interrupt__" in out:
            items = out["__interrupt__"][0].value["items"]
            review = ({"decisions": [{"action": "approve", "comment": "auto"}] * len(items)}
                      if args.auto_approve else ask_review(items))
            out = graph.invoke(Command(resume=review), config)

    if out.get("refusal"):
        print(out["refusal"])
    else:
        show(out["result"])
    print(f"\nthread_id: {config['configurable']['thread_id']}, queries: "
          f"{json.dumps(out.get('queries', []))[:300]}")


if __name__ == "__main__":
    main()
