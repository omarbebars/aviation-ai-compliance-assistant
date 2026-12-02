# Progress

## Week 1 (in progress)

### Ingestion: done
- Sources: AI Act XHTML from the Publications Office Cellar API (eur-lex.europa.eu blocks scripts with a WAF challenge), EASA Concept Paper Issue 02 (285 pages) and proposed Issue 03 (239 pages).
- 2,201 chunks in `data/processed/chunks.jsonl`: AI Act 902, EASA Issue 02 655, EASA Issue 03 644.
- AI Act: 180 recitals, article paragraphs (`Art. 10(2)`), points of long articles and annexes (`Art. 3 point (56)`, `Annex I Section B point 20`). 98.3% of source characters land in chunks; the rest are headings, kept as titles.
- EASA: sections from PDF bookmarks (`C.3.1.2`), objectives and anticipated MOCs as their own chunks. Issue 02: 132 objectives. Issue 03: 163 objectives. Every Issue 03 chunk has `proposed: true`.
- Page numbers: first words of 654 of 655 Issue 02 chunks found on the reported page.

### Findings worth keeping
- Art. 2(2): for Annex I Section B products (civil aviation, Reg. 2018/1139, is Annex I Section B point 20) only Art. 6(1), Arts. 102 to 109 and Art. 112 apply. Art. 108 point (1) makes EASA take Chapter III Section 2 into account. Golden set must test this.
- Issue 03 references Objective R-DA-02 but never defines it (SUR-DA-02 is the definition). Golden set item: the assistant must not invent it.

### Known limitations
- EASA footnotes are mixed into body text.
- Chunks up to about 4,700 characters; bge-small truncates at 512 tokens, so the tail of long chunks is invisible to dense retrieval (BM25 still sees it).

### Retrieval: done
- BM25 (`rank_bm25`), dense (OpenAI `text-embedding-3-small` in local Chroma; local CPU embedding took over 10 min and swapped on 8 GB RAM, the API takes 20 s and about $0.01), hybrid with RRF (k=60, fused from top 50 of each).
- CLI: `python -m compliance_assistant.retrieval "query" --mode bm25|dense|hybrid`.

### Golden set: drafted, not verified
- 40 items in `eval/golden.jsonl`: 25 direct lookup, 5 cross reference, 3 multi document, 3 out of scope, 4 unanswerable. Every expected id exists and every fact appears verbatim in an expected chunk (re-check after edits: `python eval/check_golden.py`).

### First retrieval numbers (33 answerable items, UNVERIFIED draft)
| Mode | Recall@5 | Recall@10 | MRR |
|---|---|---|---|
| BM25 | 0.434 | 0.480 | 0.299 |
| Dense | 0.591 | 0.758 | 0.512 |
| Hybrid (RRF) | 0.480 | 0.616 | 0.413 |

Recall@10 for dense by category: direct lookup 0.86, cross reference 0.30, multi document 0.67.

Observations:
- Hybrid is worse than dense alone. BM25 is weak on natural-language questions and equal-weight RRF lets it push dense hits out of the top 10. It still wins on exact ids ("Objective DA-01": BM25 rank 1, dense rank 5).
- Cross-reference questions fail in every mode (Art. 2(2) is not found for "Does the AI Act apply directly to AI in aircraft?"). This is the job of the agent's query planning and cross-reference following, not of single-shot retrieval.
- Do not tune BM25 or RRF weights on these 33 items: they are the test set. Split off a dev set first.

### Verification status (2026-12-02)
- Chunks: instead of a manual 20-chunk spot check, `tests/test_chunk_integrity.py` checks all 2,204 chunks against the raw sources: AI Act text verbatim in the HTML, ids match their text labels (paragraph numbers, points, recitals, objective ids), PDF chunks on their reported page. It found one more bug: Annex VIII Sections A, B and C intro sentences were merged into one chunk. Fixed.
- Golden set: Claude reviewed all 33 answerable items against their expected chunk text; all hold. Note for g027: Art. 6(1) has two cumulative conditions (safety component of an Annex I product AND third-party conformity assessment), so the expected answer is conditional. `verified_by_human` stays false: no human has verified the set yet. Reported numbers are labelled "Claude-reviewed, not human-verified" until Omar verifies.

### Open
- Omar: verify `eval/golden.jsonl` before results go into the README or thesis.
- Decide: dev/test split before any retrieval tuning.
