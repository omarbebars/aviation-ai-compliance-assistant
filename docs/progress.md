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

## Week 2: agent, citations, guardrails

### What works
- Citation verifier (`guardrails/citations.py`), deterministic: a citation must point to a chunk retrieved for this request and quote it verbatim (whitespace, case and typographic quotes normalised), 4 to 100 words. Tests use fabricated sections, unretrieved articles and one-word misquotes.
- LangGraph agent (`agent/graph.py`): scope_check, plan_queries, retrieve (dense + BM25 per query, RRF, max 8 candidates per document), grade, requery (max 2), follow_refs (forward refs and articles that cite the relevant chunks), draft, verify_citations (redraft once if most items fail), human_review interrupt (checklists), finalize with audit JSON in `data/audit/`.
- LLM: one OpenAI-compatible client; default OpenAI `gpt-5.4-mini`, Groq or Gemini via `LLM_PROVIDER`.
- CLI: `python -m compliance_assistant.agent "question"` and `--checklist "system description"` (terminal review, or `--auto-approve`).
- 32 tests, including offline graph tests with a fake LLM (refusal, fabricated citation dropped, redraft, unanswerable, review loop with edit/reject and audit trail).

### Agent eval (question mode, 40 items, UNVERIFIED draft, mean of 3 runs, range in brackets)
| Metric | Mean | Range |
|---|---|---|
| Refusal accuracy (7 should refuse, 33 should answer) | 0.958 | 0.925 to 0.975 |
| Context recall (expected ids among passages the drafter saw) | 0.810 | 0.768 to 0.864 |
| Cited recall (expected ids among final citations) | 0.706 | 0.652 to 0.753 |
| Facts found in cited quotes | 0.844 | 0.788 to 0.879 |
| Citation validity before the verifier filters | 0.953 | 0.931 to 0.972 |

Context recall by category: direct lookup 0.847, cross reference 0.611, multi document 0.833. Compare single-shot dense Recall@10: 0.86, 0.30, 0.67. The agent's gain is mostly on cross references (query planning, per-document quota, reference following).

Shown citations are valid by construction: the verifier removes the 3 to 7% that fail.

### Findings and fixes during Week 2
- Retrieval: the EASA papers discuss the AI Act so much that they crowded it out (0 AI Act chunks in the top 20 for "Does the AI Act apply directly to AI in aircraft?"). Fix: at most 8 candidates per document.
- Art. 2(2) is now reached through reverse references: Annex I Section B point 20 is retrieved, and Art. 2(2) cites Annex I.
- The drafter's `unanswerable` flag was ignored by the graph. Fixed.
- Quote cap: a 50-word maximum rejected about 20% of valid verbatim citations and caused false refusals. Raised to 100 (catches pasted paragraphs only). When all citations fail, the refusal now says so instead of claiming the documents do not answer.
- Checklist mode: the drafter cited the Machinery Directive (Annex I Section A) for aviation and listed AI Act Art. 10/12/13 as direct obligations. Fixes: checklists always include the scope chain (Art. 2(2), Art. 6(1), Annex I Section B point 20, Art. 108 point (1)) as a deliberate domain rule, and the prompt requires indirect requirements to be labelled "to be taken into account via EASA rules (not directly binding)". Question mode does not use these anchors.

### Caveats
- Run-to-run variance is large on 40 items (refusal accuracy 0.925 to 0.975). Always report the mean of several runs.
- Test-set contamination: the prompt rule on unanswerable requests was tightened after seeing g037 to g039 fail. The refusal numbers are therefore optimistic. Needs fresh unanswerable items in a held-out set.
- Unanswerable items still sometimes get "soft" answers (the drafter writes items saying the information is missing instead of refusing).
- Checklist output varies between runs; the human review step is the safeguard.
- EASA Issue 03: about 10 of 644 chunks have characters lost in PDF extraction (the font maps some glyphs, e.g. "ti", "q", "k", to spaces: "func on", "re uirements"). Quotes still verify because they are checked against the same text.
- Token cost is not tracked yet; Langfuse in Week 3 will add it.
