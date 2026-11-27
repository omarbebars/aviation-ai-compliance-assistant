# Week 1 explained

A personal walkthrough of what was built in Week 1, why each decision was made, and how to run it yourself.

---

## 1. The goal of Week 1

Before any LLM or agent can give a cited compliance answer, three things must exist:

1. **The source documents, split into small citable pieces ("chunks").** If a chunk is called `Art. 10(2)`, the assistant can cite "Article 10, paragraph 2".
2. **A search engine over those chunks.** Given a question, find the chunks that answer it.
3. **A way to measure that search engine.** Otherwise we cannot tell whether a change made things better or worse.

No LLM is involved yet. Everything in Week 1 is deterministic: the same input always gives the same output.

```
download_sources.py         ingest                         retrieval                 eval
 EUR-Lex / EASA   ->  data/raw/  ->  data/processed/chunks.jsonl  ->  BM25 / dense / hybrid  ->  Recall@k, MRR
                                     (2,202 chunks)                    (search a question)        (how good is search?)
```

---

## 2. The three source documents

| File in `data/raw/` | What it is | Binding? |
|---|---|---|
| `ai_act.html` | EU AI Act, Regulation (EU) 2024/1689 | Yes, EU law |
| `easa_cp_issue2.pdf` | EASA AI Concept Paper Issue 02: guidance for Level 1 and 2 machine learning in aviation (285 pages) | Guidance |
| `easa_cp_issue3_proposed.pdf` | EASA AI Concept Paper proposed Issue 03, June 2026 (239 pages) | No, a draft. Every chunk from it is marked `proposed` |

**How they are downloaded** (`scripts/download_sources.py`):

- The two EASA PDFs come straight from easa.europa.eu.
- The AI Act was supposed to come from eur-lex.europa.eu, but that site sits behind an anti-bot firewall (AWS WAF). After a few requests it returns an empty page with status 202 to any script. We did not try to trick it. Instead the script uses the **EU Publications Office "Cellar" API**, the official machine-readable source for the same document. Same converter version, same 226 article anchors.
- The script records a SHA-256 hash of each file in `data/raw/manifest.json`, so you can later prove which exact version was indexed.
- It refuses to save suspiciously small files (under 100 KB). That check caught the empty EUR-Lex response.

The PDFs are not committed to git (`data/` is in `.gitignore`). The repo ships the script, not the documents, as the brief requires.

---

## 3. Chunking: turning documents into citable pieces

### 3.1 The chunk format

Every chunk is one line in `data/processed/chunks.jsonl`, defined by the Pydantic model in `src/compliance_assistant/ingest/chunk_schema.py`:

```json
{
  "doc_id": "ai_act",
  "doc_version": "Regulation (EU) 2024/1689, OJ L 12.7.2024",
  "section_id": "Art. 10(2)",
  "title": "Article 10: Data and data governance",
  "page": null,
  "parent_id": "Art. 10",
  "text": "2. Training, validation and testing data sets shall be subject to data governance ...",
  "refs": [],
  "proposed": false
}
```

| Field | Why it exists |
|---|---|
| `section_id` | The citation itself. Must be unique per document. |
| `text` | The verbatim source text (only whitespace normalised). In Week 2 the citation verifier checks that a quoted span really appears in this text. |
| `parent_id` | Lets a question about "Article 10" match a chunk for "Article 10(2)". |
| `page` | For PDFs, so a human can find the text. `null` for the HTML AI Act. |
| `refs` | Other sections this chunk mentions, e.g. `["Art. 6(1)", "Annex I"]`. The agent will follow these in Week 2. |
| `proposed` | `true` for EASA Issue 03, so answers can label it as not binding. |

The chunk id used everywhere is `doc_id:section_id`, for example `ai_act:Art. 10(2)` or `easa_cp2:Objective DA-01`.

### 3.2 Why "structure-aware" chunking

Most RAG tutorials cut text every N characters. For legal text that is bad: a chunk might start in the middle of Article 9 and end in Article 10, and then there is no correct citation for it. So we cut along the document's own structure.

### 3.3 The AI Act parser (`ingest/parse_ai_act.py`)

The HTML has clean ids: `art_10` for Article 10, `010.002` for its paragraph 2, `rct_27` for Recital 27, `anx_III` for Annex III.

| Part of the Act | Chunk rule | Example id |
|---|---|---|
| Recitals (180) | One chunk each | `Recital 27` |
| Article with numbered paragraphs | One chunk per paragraph | `Art. 10(2)` |
| Short article without paragraphs | Whole article | `Art. 4` |
| Long article without paragraphs | One chunk per point | `Art. 3 point (56)` (a definition) |
| Long annex | One chunk per numbered point | `Annex III point 1`, `Annex VII point 3.1`, `Annex X point 1(a)`, `Annex I Section B point 20` |

Result: **902 chunks**, all ids unique, 98.3% of the source characters inside chunks (the rest are headings, kept as titles).

**Cross-references** are found with a regular expression: "Article 6(1)" becomes `Art. 6(1)`, "Articles 102 to 109" becomes eight refs `Art. 102` ... `Art. 109`, "Annex III" becomes `Annex III`.

**A bug worth remembering.** Articles 105 to 109 *amend other regulations*. Article 108 amends Regulation (EU) 2018/1139 (the EASA Basic Regulation) and contains the new paragraphs being inserted into it. Those inserted paragraphs carry the HTML ids of the *other* regulation (`017.003` = Article 17(3) of 2018/1139). The first version of the parser labelled them `Art. 108(3)`, a citation that does not exist. The fix: only trust paragraph ids that start with the article's own number. A test now guarantees `Art. 108(3)` never appears.

### 3.4 The EASA parser (`ingest/parse_easa.py`)

PDFs have no clean ids, so this was the hardest part.

**Sections** come from the PDF bookmarks (the clickable table of contents). The bookmarks are flat: "C. AI trustworthiness guidelines" and "3.1.2. Requirements..." sit at the same level. The parser rebuilds the full id by remembering the last chapter letter: `C` + `3.1.2` = `C.3.1.2`.

**Objectives** are what matter most in EASA guidance. They look like this in the PDF (bold label, then text):

> **Objective DA-01:** The applicant should describe the proposed learning assurance process ...
>
> **Anticipated MOC DA-01:** The set of plans should include a plan for learning assurance ...

(MOC = Means of Compliance, i.e. how you can show you meet the objective.)

Each objective and each MOC becomes its own chunk (`Objective DA-01`, `MOC DA-01`) with the section as parent and the correct page. The remaining section text is packed into chunks of up to about 1,500 characters at paragraph boundaries; if a section needs several, they are named `C.3.1.2 (part 2)`, etc.

The parser also strips the 7 header and footer lines repeated on every page ("Page X of Y", "Proprietary document...").

**Bugs found by checking the output against the PDFs:**

| Problem | Effect | Fix |
|---|---|---|
| Headings like `3.1.10.Verification` have no space after the number | 5 sections not found | Allow the number to touch the first word |
| Objectives are repeated in later use-case chapters and tables | Duplicate ids; some objectives took text from the wrong place (EXP-01 came from a table on p. 86 instead of its definition on p. 91) | The defining occurrence is the first one followed by a colon |
| Issue 03 uses compound ids like `SU-LM-14`, `SURK-DA-07` | 87 of 163 Issue 03 objectives were silently missing | Wider id pattern |
| Ids with suffixes like `DM-02-SL` (supervised learning) | Cut to `DM-02`, losing the SL/UL distinction | Allow a suffix |
| Parts of long sections all got the section's first page | Wrong page numbers in citations | Look up each part's own first words in the PDF; 654 of 655 Issue 02 chunks now land on the right page |

Result: **Issue 02: 656 chunks, 134 objectives. Issue 03: 644 chunks, 163 objectives.**

Known limitation: EASA footnotes end up mixed into body text. Harmless for search, so left as is.

### 3.5 The aviation finding

While checking the AI Act chunks, the text confirmed the most important domain point of the project:

- **Art. 2(2):** for high-risk AI in products covered by **Annex I Section B**, "only Article 6(1), Articles 102 to 109 and Article 112 apply".
- **Annex I Section B point 20** is Regulation (EU) 2018/1139: civil aviation.
- **Art. 108 point (1)** amends 2018/1139 so that, when EASA rules cover AI safety components, "the requirements set out in Chapter III, Section 2" of the AI Act (Articles 8 to 15) "shall be taken into account".

In plain words: **the AI Act's high-risk requirements do not apply directly to an aircraft AI system. They reach it through EASA rules.** A naive assistant that tells you "comply with AI Act Article 10" for a runway detector is wrong in an important way. This is a golden-set question and a strong thesis talking point.

A second finding: EASA Issue 03 refers to "Objective R-DA-02" but never defines it (the definition is `SUR-DA-02`). The assistant must not invent an R-DA-02. Also a golden-set question.

---

## 4. Retrieval: finding the right chunks for a question

Code in `src/compliance_assistant/retrieval/`. Three modes:

### 4.1 BM25 (keyword search), `bm25.py`

Classic search-engine scoring. A chunk scores high when it contains the question's words, especially rare ones. "DA-01" is rare, so a chunk containing it scores very high.

- The text indexed is `section_id + title + text`, so searching "Article 10" also hits on the id.
- The tokenizer keeps objective ids whole (`su-lm-14` stays one token instead of three).
- Strength: exact terms and ids. Weakness: it does not know that "labelling errors" and "data quality" are related.

### 4.2 Dense (semantic search), `dense.py`

Each chunk is turned into a vector of numbers (an "embedding") that captures its meaning. The question is turned into a vector too, and we return the chunks whose vectors are closest (cosine similarity).

- Embeddings come from the **OpenAI API, model `text-embedding-3-small`**. We first tried running a small model locally, but on the 8 GB ThinkPad it took over 10 minutes and started swapping memory. The API embeds all 2,202 chunks in about 20 seconds for about $0.01.
- Vectors are stored locally in **ChromaDB** (`data/index/`). The index stores a fingerprint of the chunks, so it rebuilds only when the chunks change. Each search then costs one tiny API call to embed the question.
- Strength: understands paraphrases. Weakness: weak on exact ids. For "Objective DA-01" it ranks the right chunk 5th, because several DA objectives "mean" similar things.

### 4.3 Hybrid with Reciprocal Rank Fusion, `fusion.py`

Run both searches, then merge the two ranked lists. RRF gives each chunk a score of

```
score = sum over both lists of  1 / (60 + rank in that list)
```

A chunk ranked 1st in one list gets 1/61. A chunk that appears in *both* lists collects points twice, so agreement wins. The function is about 10 lines.

### 4.4 Try it yourself

```
C:\Users\omare\.venvs\compliance\Scripts\activate
cd C:\Users\omare\OneDrive\Desktop\AI-project

python -m compliance_assistant.retrieval "What does the AI Act require for data governance?"
python -m compliance_assistant.retrieval "Objective DA-01" --mode bm25
python -m compliance_assistant.retrieval "Objective DA-01" --mode dense -k 10
```

Results show the document, the citation id, the page for PDFs, and `[PROPOSED]` for Issue 03.

---

## 5. Measuring search quality

### 5.1 The golden set, `eval/golden.jsonl`

40 test questions, each with the chunk ids that should be found:

```json
{"id": "g003", "question": "Our training data has labelling errors and gaps. What quality bar does the AI Act set for data sets?",
 "category": "direct_lookup", "expected_section_ids": ["ai_act:Art. 10(3)"],
 "must_include_facts": ["sufficiently representative", "free of errors and complete"],
 "should_refuse": false, "verified_by_human": false}
```

| Category | Count | Tests |
|---|---|---|
| `direct_lookup` | 25 | One clear answer in one place |
| `cross_reference` | 5 | The answer needs links between sections (e.g. the Art. 2(2) aviation question) |
| `multi_document` | 3 | The answer needs both the AI Act and EASA |
| `out_of_scope` | 3 | Must refuse (banana bread, flight prices, coding) |
| `unanswerable` | 4 | Must say it does not know (R-DA-02, DO-178C, FAA, a non-existent Issue 04) |

Many questions are written the way an engineer would ask, not copied from the regulation ("The GPU we train on differs from the embedded target hardware..."). Questions copied from the text would make keyword search look better than it really is.

`python eval/check_golden.py` checks that every expected id exists and every "must include" fact appears word for word in an expected chunk. So the golden set cannot contain made-up legal text.

**Important:** I drafted these. They only count after **you** verify each one and set `verified_by_human: true`.

### 5.2 The metrics

For each question we search and take the top 10 results.

- **Recall@k:** of the chunks that should be found, what fraction appears in the top k? If a question expects 2 chunks and 1 is in the top 5, Recall@5 = 0.5.
- **MRR (Mean Reciprocal Rank):** where does the first correct chunk appear? Rank 1 scores 1.0, rank 2 scores 0.5, rank 5 scores 0.2, not found scores 0. Averaged over all questions. It rewards putting the right answer at the top, which matters because the LLM reads the top results first.

A hit counts if the retrieved chunk's id equals the expected id, or if its parent does (expecting `Art. 10` is satisfied by `Art. 10(2)`).

Run it: `python eval/run_retrieval_eval.py --include-unverified`

### 5.3 First results (33 answerable questions, unverified draft)

| Mode | Recall@5 | Recall@10 | MRR |
|---|---|---|---|
| BM25 | 0.434 | 0.480 | 0.299 |
| Dense | **0.591** | **0.758** | **0.512** |
| Hybrid (RRF) | 0.480 | 0.616 | 0.413 |

Dense Recall@10 by category: direct lookup 0.86, cross reference 0.30, multi document 0.67.

**How to read this:**

1. **Semantic search is clearly best on natural-language questions.**
2. **Hybrid is worse than dense alone.** BM25 is weak on these questions, and RRF gives it equal weight, so its bad results push good dense results out of the top 10. Hybrid still matters for exact ids. This is a real, reportable result; the brief asks for honest numbers, including where a technique does not help.
3. **Cross-reference questions fail in every mode.** "Does the AI Act apply directly to AI in aircraft?" never finds Art. 2(2), because the question shares neither words nor meaning with "only Article 6(1), Articles 102 to 109 and Article 112 apply". No single search can solve this. The Week 2 agent can: it plans several searches and follows the `refs` links.
4. **We did not tune anything to improve these numbers.** These questions are the test set. Tuning on the test set and then reporting the same numbers would be cheating yourself. If we tune later, we first set aside separate "dev" questions.

---

## 6. Tests

`pytest` runs 12 tests. The important ones lock in the bugs we fixed, so they cannot come back:

- `Art. 108(3)` must not exist; `Art. 108 point (1)` must mention Article 17.
- `Art. 2(2)` must reference `Art. 6(1)`, `Annex I`, `Art. 108`, `Art. 112`.
- Issue 02 has exactly 134 objectives; `Objective EXP-01` is on page 91; `DM-02-SL` and `DM-02-UL` both exist.
- Issue 03 contains `SU-LM-14` and `SURK-DA-07`, all chunks are `proposed`, and `R-DA-02` does not exist.
- RRF ranks a chunk found by both searches above chunks found by one.

Tests that need the downloaded PDFs skip themselves if the files are missing (useful for CI later).

---

## 7. File map

```
AI-project/
  PROJECT_BRIEF.md                 scope and plan (source of truth)
  pyproject.toml                   dependencies with exact versions
  .env                             your API keys (never committed)
  .env.example                     template for .env
  scripts/download_sources.py      fetch the 3 documents + SHA-256 manifest
  src/compliance_assistant/
    ingest/
      chunk_schema.py              the Chunk model, read/write jsonl
      parse_ai_act.py              AI Act HTML -> chunks
      parse_easa.py                EASA PDFs -> chunks
      __main__.py                  python -m compliance_assistant.ingest
    retrieval/
      bm25.py                      keyword search
      dense.py                     OpenAI embeddings + Chroma
      fusion.py                    Reciprocal Rank Fusion
      __init__.py                  Retriever: one search() for all modes
      __main__.py                  python -m compliance_assistant.retrieval "query"
  eval/
    golden.jsonl                   40 test questions (to verify)
    check_golden.py                validates golden.jsonl
    run_retrieval_eval.py          Recall@k and MRR per mode
    results/retrieval_draft.json   first results
  tests/                           pytest
  docs/
    progress.md                    status notes per milestone
    spot_check_chunks.md           20 random chunks for you to check
    week1_explained.md             this file
  data/ (not in git)
    raw/                           downloaded documents
    processed/chunks.jsonl         2,202 chunks
    index/                         Chroma vector index
```

---

## 8. Commands, start to finish

```
C:\Users\omare\.venvs\compliance\Scripts\activate
cd C:\Users\omare\OneDrive\Desktop\AI-project

python scripts/download_sources.py          # 1. fetch documents
python -m compliance_assistant.ingest       # 2. build chunks.jsonl
python -m compliance_assistant.retrieval "your question"   # 3. search
python eval/check_golden.py                 # 4. validate the golden set
python eval/run_retrieval_eval.py --include-unverified     # 5. measure search
pytest                                      # tests
```

Note: the virtual environment lives in `C:\Users\omare\.venvs\compliance`, outside OneDrive, so OneDrive does not sync hundreds of MB of packages.

---

## 9. Decisions that differ from the brief

| Brief said | We did | Why |
|---|---|---|
| Python 3.11 | Python 3.12 | 3.11 is not installed; all libraries support 3.12 |
| Local embeddings (bge-small or MiniLM) | OpenAI `text-embedding-3-small` | Local embedding took over 10 minutes and swapped on 8 GB RAM; you approved the API |
| Download AI Act from EUR-Lex | Publications Office Cellar API | EUR-Lex blocks scripts; Cellar is the official API for the same document |

---

## 10. What is left from Week 1

- **You:** verify `eval/golden.jsonl` (question sensible? expected chunk really answers it?) and set `verified_by_human: true`. Then rerun `python eval/check_golden.py`.
- **You:** tick the 20 chunks in `docs/spot_check_chunks.md` against the sources.
- **Decide:** create the private GitHub repo.

---

## 11. Glossary

| Term | Meaning |
|---|---|
| RAG | Retrieval-Augmented Generation: search for relevant text first, then let the LLM answer using only that text |
| Chunk | One small, citable piece of a source document |
| Embedding | A vector of numbers representing the meaning of a text |
| BM25 | Standard keyword-based ranking formula |
| RRF | Reciprocal Rank Fusion: merges ranked lists by summing 1/(60 + rank) |
| Recall@k | Fraction of the expected chunks found in the top k results |
| MRR | Average of 1 / rank of the first correct result |
| Golden set | Hand-verified test questions with known correct answers |
| ODD | Operational Design Domain: the conditions an ML system is designed to work in (e.g. weather, lighting, runway types) |
| MOC | Means of Compliance: an accepted way to show an objective is met |
| Learning assurance | EASA's term for showing that the ML training process (data, model, verification) is sound |
| Annex I Section B | List in the AI Act of sector laws (including civil aviation) whose products get only a few AI Act articles directly |
