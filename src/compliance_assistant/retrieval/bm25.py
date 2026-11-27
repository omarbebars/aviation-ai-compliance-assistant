import re

from rank_bm25 import BM25Okapi

from compliance_assistant.ingest.chunk_schema import Chunk

TOKEN = re.compile(r"\w+(?:-\w+)*")  # keeps objective ids whole: "da-01", "su-lm-14"


def tokenize(text: str) -> list[str]:
    return TOKEN.findall(text.lower())


def index_text(c: Chunk) -> str:
    return f"{c.section_id} {c.title} {c.text}"


class BM25:
    # ponytail: rebuilt in memory on start (about 1 s for 2.2k chunks), persist if corpus grows
    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        self.bm25 = BM25Okapi([tokenize(index_text(c)) for c in chunks])

    def search(self, query: str, k: int = 10) -> list[tuple[Chunk, float]]:
        scores = self.bm25.get_scores(tokenize(query))
        top = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)[:k]
        return [(self.chunks[i], float(scores[i])) for i in top]
