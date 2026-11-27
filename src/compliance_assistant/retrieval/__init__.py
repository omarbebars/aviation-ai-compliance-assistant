import os
from functools import cached_property
from pathlib import Path

from dotenv import load_dotenv

from compliance_assistant.ingest.chunk_schema import Chunk, read_jsonl
from compliance_assistant.retrieval.bm25 import BM25
from compliance_assistant.retrieval.dense import Dense
from compliance_assistant.retrieval.fusion import rrf

ROOT = Path(__file__).resolve().parents[3]
load_dotenv(ROOT / ".env")
DEFAULT_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
MODES = ("bm25", "dense", "hybrid")


class Retriever:
    def __init__(self, chunks: list[Chunk] | None = None, model: str = DEFAULT_MODEL):
        self.chunks = chunks or read_jsonl(ROOT / "data" / "processed" / "chunks.jsonl")
        self.model = model

    @cached_property
    def bm25(self) -> BM25:
        return BM25(self.chunks)

    @cached_property
    def dense(self) -> Dense:
        return Dense(self.chunks, self.model, ROOT / "data" / "index")

    def search(self, query: str, mode: str = "hybrid", k: int = 10) -> list[tuple[Chunk, float]]:
        if mode == "bm25":
            return self.bm25.search(query, k)
        if mode == "dense":
            return self.dense.search(query, k)
        if mode == "hybrid":
            pool = max(k, 50)  # fuse deeper lists than we return
            return rrf([self.bm25.search(query, pool), self.dense.search(query, pool)])[:k]
        raise ValueError(f"mode must be one of {MODES}")
