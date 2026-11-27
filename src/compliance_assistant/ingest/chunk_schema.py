import json
from pathlib import Path

from pydantic import BaseModel


class Chunk(BaseModel):
    doc_id: str  # "ai_act", "easa_cp2", "easa_cp3"
    doc_version: str
    section_id: str  # citation-ready id, e.g. "Art. 10(2)", "Annex III point 1"
    title: str
    page: int | None  # None for HTML sources
    parent_id: str | None
    text: str  # verbatim source text (whitespace normalised), used for quote checks
    refs: list[str] = []  # section ids this chunk refers to, e.g. ["Art. 6(1)", "Annex III"]
    proposed: bool = False  # True for EASA Issue 03 (not binding)

    @property
    def chunk_id(self) -> str:
        return f"{self.doc_id}:{self.section_id}"


def write_jsonl(chunks: list[Chunk], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(c.model_dump_json() + "\n")


def read_jsonl(path: Path) -> list[Chunk]:
    with path.open(encoding="utf-8") as f:
        return [Chunk(**json.loads(line)) for line in f]
