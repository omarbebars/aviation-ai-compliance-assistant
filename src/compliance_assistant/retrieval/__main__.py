"""python -m compliance_assistant.retrieval "query" [--mode hybrid] [-k 5]"""

import argparse

from compliance_assistant.retrieval import MODES, Retriever


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("query")
    ap.add_argument("--mode", choices=MODES, default="hybrid")
    ap.add_argument("-k", type=int, default=5)
    args = ap.parse_args()
    for rank, (c, score) in enumerate(Retriever().search(args.query, args.mode, args.k), 1):
        flag = " [PROPOSED]" if c.proposed else ""
        page = f" p.{c.page}" if c.page else ""
        print(f"{rank}. {c.doc_id} | {c.section_id}{page}{flag} | {score:.3f}")
        print(f"   {c.text[:200]}\n")


if __name__ == "__main__":
    main()
