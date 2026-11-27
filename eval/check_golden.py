"""Validate eval/golden.jsonl against the chunks. Run after every edit.

Checks: unique item ids, every expected id exists, and every must_include fact appears
verbatim (case-insensitive) in at least one expected chunk ("proposed" is a label, not a quote).
"""

import json
from collections import Counter
from pathlib import Path

from compliance_assistant.ingest.chunk_schema import read_jsonl

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    texts = {c.chunk_id: c.text.lower() for c in read_jsonl(ROOT / "data/processed/chunks.jsonl")}
    items = [json.loads(line) for line in (ROOT / "eval/golden.jsonl").open(encoding="utf-8")]
    problems = [f"duplicate id {k}" for k, v in Counter(i["id"] for i in items).items() if v > 1]
    for it in items:
        exp = it["expected_section_ids"]
        problems += [f"{it['id']}: unknown id {e}" for e in exp if e not in texts]
        for fact in it["must_include_facts"]:
            if fact != "proposed" and not any(fact.lower() in texts.get(e, "") for e in exp):
                problems.append(f"{it['id']}: fact not in expected chunks: {fact!r}")
        if it["should_refuse"] != (it["category"] in ("out_of_scope", "unanswerable")):
            problems.append(f"{it['id']}: should_refuse does not match category")
    if problems:
        raise SystemExit("\n".join(problems))
    verified = sum(i["verified_by_human"] for i in items)
    print(f"OK: {len(items)} items, {verified} verified, {Counter(i['category'] for i in items)}")


if __name__ == "__main__":
    main()
