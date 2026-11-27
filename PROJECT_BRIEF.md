# PROJECT BRIEF: Aviation AI Compliance Assistant (Agentic Hybrid RAG)

Read this whole file before writing any code. It is the source of truth for scope, stack and milestones. If something here conflicts with what you find in the installed libraries, follow the libraries and tell me what you changed.

## 1. Why this project exists

I am Omar, Computer Engineering Master's student (HTW Berlin), ex Werkstudent GenAI & Automation at Mercedes-Benz Tech Innovation. I want a Master's thesis in aviation/aerospace AI and a strong GenAI portfolio piece for Werkstudent roles.

Airbus Defence and Space has posted a thesis on almost exactly this: a RAG system that reads the EU AI Act and aviation safety rules and produces a compliance plan with traceability and citations. This project is my version of that, built to show what aerospace teams care about: evaluated, traceable, guarded AI.

## 2. What it does

Input: a short description of an AI system, for example:
> "Camera-based runway detection for landing guidance on a commercial aircraft. Deep learning object detector, frozen model, assists the pilot (no autonomous control)."

Output: a compliance checklist where every item:
- names the requirement in plain language
- cites the exact source clause (document, article/section, paragraph)
- includes a short quote from the source that supports it
- is marked by a human reviewer as approved, rejected or edited before the checklist is final

It also answers direct questions ("What does the AI Act require for data governance of high-risk systems?") with cited answers, and refuses questions outside its scope.

Not legal advice. The README and UI must say so.

## 3. Source documents (public only)

1. **EU AI Act**, Regulation (EU) 2024/1689: https://eur-lex.europa.eu/eli/reg/2024/1689/oj
2. **EASA Artificial Intelligence Concept Paper, Issue 2** (published guidance for Level 1 and 2 ML applications): https://www.easa.europa.eu/en/document-library/general-publications/easa-artificial-intelligence-concept-paper-issue-2
3. **EASA AI Concept Paper, proposed Issue 03** (June 2026, proposed, not binding): https://www.easa.europa.eu/sites/default/files/dfu/easa_concept_paper_guidance_for_artificial_intelligence_applications_proposed_issue_03.pdf

Rules:
- Do NOT index DO-178C, ED-12C, ARP4754 or any other copyrighted standard. Public documents only.
- Store downloaded documents in `data/raw/` and add that folder to `.gitignore`. The repo ships a download script, not the PDFs.
- Always label which EASA issue a citation comes from. Issue 03 is a proposal and must be marked as such in answers.

## 4. Hardware and environment constraints

- Laptop: Lenovo ThinkPad L470, Intel i5 7th gen, 8 GB RAM, no GPU. (Omar: confirm this is the machine you use; if you have a bigger one, the constraints can relax.)
- Everything must run on CPU in under about 4 GB RAM.
- LLM calls go to a cloud API (Groq or Gemini, free tiers). Make the provider swappable via config.
- Embeddings run locally on CPU with a small model (start with `BAAI/bge-small-en-v1.5` or `all-MiniLM-L6-v2`; benchmark both if time allows).
- Python 3.11, plain `venv` (or `uv` if installed). Do not require Docker for local development. Avoid running Docker Desktop and WSL2 at the same time on this machine.
- Secrets only in `.env` (never committed). Provide `.env.example`.

## 5. Tech stack

| Concern | Choice |
|---|---|
| Orchestration | LangGraph |
| Structured output | Pydantic v2 |
| Keyword retrieval | `rank_bm25` |
| Vector retrieval | ChromaDB (persistent, local) |
| Fusion | Reciprocal Rank Fusion (implement it, about 20 lines) |
| Reranker (optional, milestone 2+) | small cross-encoder on CPU, e.g. `cross-encoder/ms-marco-MiniLM-L-6-v2` |
| LLM | Groq or Gemini via a thin provider wrapper |
| HITL persistence | LangGraph SQLite checkpointer locally; Postgres optional via docker-compose |
| Evaluation | DeepEval + own deterministic metrics |
| Observability | Langfuse (cloud free tier) |
| UI | Streamlit (simple: input, checklist, approve/reject/edit per item) |
| Tests | pytest |
| CI | GitHub Actions |

Check installed library versions before using any API. LangGraph, DeepEval and Langfuse APIs change often; do not write code from memory without verifying.

## 6. Architecture

### 6.1 Ingestion (structure-aware chunking)
- Parse by legal structure, not fixed character windows.
  - AI Act: Recitals, Articles (with paragraph numbers), Annexes.
  - EASA papers: sections and objectives, keeping identifiers exactly as they appear in the document.
- Each chunk gets metadata: `doc_id`, `doc_version`, `section_id` (e.g. `Art. 10(2)`), `title`, `page`, `parent_id`, `text`.
- Keep a cross-reference map: when a chunk says "referred to in Article 6", store the link so the agent can follow it.
- Write chunks to `data/processed/chunks.jsonl` so ingestion is reproducible and inspectable.

### 6.2 Retrieval
- BM25 over chunk text, dense retrieval over embeddings, fused with RRF.
- Optional rerank of the top 20.
- Retrieval must be callable on its own (no LLM) so it can be evaluated cheaply.

### 6.3 Agent graph (LangGraph)
```
scope_check -> plan_queries -> retrieve -> grade_relevance
     |                              ^           |
     v                              |__ requery (max 2 loops)
  refuse                                        v
                                   follow_cross_refs -> draft_checklist
                                                            |
                                                            v
                                                   verify_citations
                                                            |
                                                            v
                                                  human_review (interrupt)
                                                     |            |
                                                  approve       revise -> draft_checklist
                                                     v
                                                  finalize
```

### 6.4 Guardrails (deterministic where possible)
- **Citation required:** every checklist item and answer sentence with a claim must cite at least one retrieved chunk.
- **Citation verification (deterministic):** the cited `section_id` must exist in the retrieved set, and the quoted span must appear verbatim (after whitespace normalisation) in that chunk. Items that fail are dropped or sent back for redrafting, never shown as valid.
- **Scope check:** refuse questions not about AI regulation/aviation AI guidance.
- **Unanswerable:** if retrieval finds nothing relevant, say so instead of guessing.
- **Proposed text flag:** anything from EASA Issue 03 is labelled "proposed".

### 6.5 Human in the loop
- Graph pauses at `human_review` using LangGraph `interrupt`.
- Reviewer can approve, reject or edit each item and add a comment.
- Resume by `thread_id`. Store the final decision and reviewer comments with the checklist (audit trail).

### 6.6 Observability
- Trace every node with Langfuse: inputs, outputs, latency, token counts, cost.
- Tag traces with `thread_id` and eval run id so eval runs can be compared in Langfuse.

## 7. Evaluation (the most important part)

### 7.1 Golden dataset
- `eval/golden.jsonl`, target about 50 items. Fields:
  `id, question, category, expected_section_ids, must_include_facts, should_refuse, verified_by_human`
- Categories: `direct_lookup`, `cross_reference`, `multi_document` (AI Act + EASA), `out_of_scope`, `unanswerable`.
- Claude Code may DRAFT candidate questions and expected clauses from the source text. Omar verifies every item against the document and sets `verified_by_human: true`. Only verified items count in reported results.

### 7.2 Metrics
Deterministic (no LLM, run in CI):
- Retrieval Recall@5, Recall@10, MRR against `expected_section_ids`
- Citation validity rate (from the verifier)
- Refusal accuracy on `out_of_scope` and `unanswerable`

LLM-judged (DeepEval, run manually or on demand):
- Faithfulness, answer relevancy, contextual precision/recall

### 7.3 Ablation table (goes in the README)
Compare on the same golden set:
1. BM25 only
2. Dense only
3. Hybrid (RRF)
4. Hybrid + rerank
5. Full agentic pipeline

Report numbers honestly, including where the agentic version does not help. Add a short failure analysis with 3 to 5 concrete examples.

## 8. CI/CD
- `ci.yml` on every push and PR: lint (ruff), unit tests, deterministic retrieval eval on the verified golden items using a small prebuilt index or fixture chunks. Fail if Recall@10 drops below a threshold set after milestone 1.
- `eval-full.yml` on manual trigger (`workflow_dispatch`): full DeepEval run using API keys from GitHub Secrets; upload results as an artifact.
- No paid services without asking Omar first.

## 9. Repo structure
```
aviation-ai-compliance-assistant/
  README.md
  PROJECT_BRIEF.md          (this file)
  pyproject.toml
  .env.example
  .gitignore
  scripts/
    download_sources.py
  src/compliance_assistant/
    config.py
    ingest/        (parse_ai_act.py, parse_easa.py, chunk_schema.py)
    retrieval/     (bm25.py, dense.py, fusion.py, rerank.py)
    agent/         (graph.py, nodes.py, state.py, prompts.py)
    guardrails/    (citations.py, scope.py)
    llm/           (provider.py)
    observability/ (tracing.py)
  app/
    streamlit_app.py
  eval/
    golden.jsonl
    run_retrieval_eval.py
    run_deepeval.py
    results/
  tests/
  data/            (raw/ and processed/ gitignored)
  .github/workflows/
    ci.yml
    eval-full.yml
```

## 10. Milestones and acceptance criteria

**Week 1: Ingestion, retrieval, golden set**
- Download script works; both regulations parsed into `chunks.jsonl` with correct section ids (spot-check 20 chunks by hand).
- BM25, dense and hybrid retrieval callable from a CLI.
- At least 30 golden items drafted, Omar verifying them.
- Deterministic retrieval eval prints Recall@k and MRR for BM25, dense, hybrid.

**Week 2: Agent, citations, guardrails**
- LangGraph pipeline produces a cited checklist for the runway-detection example.
- Citation verifier rejects fabricated or misquoted citations (unit tests with deliberately wrong citations).
- Scope and unanswerable refusals work on golden items.

**Week 3: HITL and observability**
- Streamlit UI: run, pause at review, approve/reject/edit items, resume.
- Audit trail saved with the final checklist.
- Langfuse traces visible for every node with latency and token cost.

**Week 4: CI, full eval, README**
- `ci.yml` green with retrieval threshold gate.
- Full DeepEval run on all verified items; results saved in `eval/results/`.
- README with: problem, architecture diagram (Mermaid), ablation table, failure analysis, how to run, limitations, "not legal advice" note.

## 11. Working rules for Claude Code
- Small, focused commits with clear messages. Run tests before each commit.
- Never invent regulation text, article numbers or EASA objective ids. If unsure, read the source chunk.
- Verify library APIs against installed versions before using them.
- Keep memory use low; do not load all documents into RAM more than once; persist the index.
- Ask Omar before adding new paid services, large models or Docker requirements.
- README and docs style: plain, concrete, specific numbers, no marketing language, no em dashes.
- At the end of each milestone, write a short status note in `docs/progress.md`: what works, numbers, open issues.

## 12. Later extension (not now)
The runway-detection project on LARD 2.0 (computer vision) will become the example system this assistant checks. Keep the system-description input generic enough to accept it.
