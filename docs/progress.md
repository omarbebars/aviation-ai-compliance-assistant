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

### Open
- Omar: spot-check `docs/spot_check_chunks.md`.
- Next: BM25, dense and hybrid retrieval with a CLI.
