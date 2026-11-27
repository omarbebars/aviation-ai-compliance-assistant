"""Deterministic retrieval eval: Recall@5, Recall@10, MRR per mode (no LLM).

Matching rule: a retrieved chunk hits an expected id if its chunk_id equals it, or if its
parent equals it (so expecting "ai_act:Art. 10" is satisfied by "Art. 10(2)").
Only verified items count unless --include-unverified is given.

python eval/run_retrieval_eval.py [--include-unverified] [--out eval/results/x.json]
"""

import argparse
import json
from pathlib import Path

from compliance_assistant.retrieval import MODES, Retriever

ROOT = Path(__file__).resolve().parents[1]


def hits(chunk, expected: set[str]) -> set[str]:
    parent = f"{chunk.doc_id}:{chunk.parent_id}" if chunk.parent_id else None
    return expected & {chunk.chunk_id, parent}


def score(ranked, expected: set[str]) -> dict[str, float]:
    found_at: dict[str, int] = {}
    for rank, (chunk, _) in enumerate(ranked, 1):
        for e in hits(chunk, expected):
            found_at.setdefault(e, rank)
    first = min(found_at.values(), default=None)
    return {
        "recall@5": sum(r <= 5 for r in found_at.values()) / len(expected),
        "recall@10": sum(r <= 10 for r in found_at.values()) / len(expected),
        "mrr": 1 / first if first else 0.0,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--include-unverified", action="store_true")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()

    items = [json.loads(line) for line in (ROOT / "eval/golden.jsonl").open(encoding="utf-8")]
    items = [i for i in items if i["expected_section_ids"]
             and (i["verified_by_human"] or args.include_unverified)]
    if not items:
        raise SystemExit("No verified items yet. Use --include-unverified for drafts.")

    r = Retriever()
    report = {"n_items": len(items), "verified_only": not args.include_unverified, "modes": {}}
    for mode in MODES:
        per_item = []
        for it in items:
            s = score(r.search(it["question"], mode, 10), set(it["expected_section_ids"]))
            per_item.append({"id": it["id"], "category": it["category"], **s})
        agg = {m: round(sum(p[m] for p in per_item) / len(per_item), 3)
               for m in ("recall@5", "recall@10", "mrr")}
        report["modes"][mode] = {"overall": agg, "items": per_item}

    label = "verified" if report["verified_only"] else "UNVERIFIED DRAFT"
    print(f"{len(items)} items ({label})\n{'mode':8}{'R@5':>7}{'R@10':>7}{'MRR':>7}")
    for mode, res in report["modes"].items():
        o = res["overall"]
        print(f"{mode:8}{o['recall@5']:>7}{o['recall@10']:>7}{o['mrr']:>7}")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
