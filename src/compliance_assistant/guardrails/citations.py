"""Deterministic citation verification: no LLM involved.

A citation is valid only if (1) it points to a chunk that was actually retrieved for this
request, and (2) its quote appears verbatim in that chunk after normalising whitespace,
case and typographic quotes/dashes.
"""

import re

from pydantic import BaseModel

from compliance_assistant.ingest.chunk_schema import Chunk

MIN_QUOTE_WORDS = 4  # "shall be" proves nothing
MAX_QUOTE_WORDS = 100  # catches pasted paragraphs; length is readability, not correctness
_TYPO = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"',
                       "–": "-", "—": "-", "\xa0": " "})


class Citation(BaseModel):
    chunk_id: str  # "ai_act:Art. 10(3)"
    quote: str


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.translate(_TYPO)).strip().lower()


def verify(citation: Citation, retrieved: dict[str, Chunk]) -> str | None:
    """Return None if valid, else the reason it failed."""
    chunk = retrieved.get(citation.chunk_id)
    if chunk is None:
        return f"{citation.chunk_id} was not retrieved for this request"
    quote = normalise(citation.quote).strip(" .\"'")
    if len(quote.split()) < MIN_QUOTE_WORDS:
        return f"quote too short (fewer than {MIN_QUOTE_WORDS} words)"
    if len(quote.split()) > MAX_QUOTE_WORDS:
        return f"quote too long (more than {MAX_QUOTE_WORDS} words)"
    if quote not in normalise(chunk.text):
        return f"quote not found verbatim in {citation.chunk_id}"
    return None
