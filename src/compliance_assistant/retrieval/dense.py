import hashlib
import re
from pathlib import Path

import chromadb
from openai import OpenAI

from compliance_assistant.ingest.chunk_schema import Chunk
from compliance_assistant.retrieval.bm25 import index_text


class Dense:
    """OpenAI embeddings in a local Chroma collection, rebuilt only when the chunks change."""

    def __init__(self, chunks: list[Chunk], model: str, index_dir: Path):
        self.chunks = {c.chunk_id: c for c in chunks}
        self.model = model
        self.client = OpenAI()  # reads OPENAI_API_KEY
        fingerprint = hashlib.sha256(
            "".join(c.model_dump_json() for c in chunks).encode()
        ).hexdigest()[:16]
        db = chromadb.PersistentClient(path=str(index_dir))
        name = re.sub(r"[^a-zA-Z0-9_-]", "_", model)
        col = db.get_or_create_collection(
            name, configuration={"hnsw": {"space": "cosine"}}, embedding_function=None
        )
        if (col.metadata or {}).get("fingerprint") != fingerprint:
            db.delete_collection(name)
            col = db.create_collection(
                name,
                configuration={"hnsw": {"space": "cosine"}},
                metadata={"fingerprint": fingerprint},
                embedding_function=None,
            )
            self._build(col, chunks)
        self.col = col

    def embed(self, texts: list[str]) -> list[list[float]]:
        resp = self.client.embeddings.create(model=self.model, input=texts)
        return [d.embedding for d in resp.data]

    def _build(self, col, chunks: list[Chunk], batch: int = 100) -> None:
        print(f"Embedding {len(chunks)} chunks with {self.model} (one-time)...", flush=True)
        for i in range(0, len(chunks), batch):
            part = chunks[i : i + batch]
            col.add(ids=[c.chunk_id for c in part], embeddings=self.embed([index_text(c) for c in part]))

    def search(self, query: str, k: int = 10) -> list[tuple[Chunk, float]]:
        res = self.col.query(query_embeddings=self.embed([query]), n_results=k)
        return [
            (self.chunks[i], 1 - d) for i, d in zip(res["ids"][0], res["distances"][0], strict=True)
        ]
