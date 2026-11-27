"""python -m compliance_assistant.ingest  ->  data/processed/chunks.jsonl"""

from collections import Counter
from pathlib import Path

from compliance_assistant.ingest import parse_ai_act, parse_easa
from compliance_assistant.ingest.chunk_schema import write_jsonl

ROOT = Path(__file__).resolve().parents[3]
RAW, OUT = ROOT / "data" / "raw", ROOT / "data" / "processed" / "chunks.jsonl"


def main() -> None:
    chunks = parse_ai_act.parse(RAW / "ai_act.html")
    chunks += parse_easa.parse(RAW / "easa_cp_issue2.pdf", "easa_cp2")
    chunks += parse_easa.parse(RAW / "easa_cp_issue3_proposed.pdf", "easa_cp3")
    dups = [k for k, v in Counter(c.chunk_id for c in chunks).items() if v > 1]
    if dups:
        raise SystemExit(f"Duplicate chunk ids: {dups[:10]}")
    write_jsonl(chunks, OUT)
    print(f"{len(chunks)} chunks -> {OUT}")
    print(Counter(c.doc_id for c in chunks))


if __name__ == "__main__":
    main()
