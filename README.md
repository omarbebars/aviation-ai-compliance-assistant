# Aviation AI Compliance Assistant

An assistant that reads European AI rules for aviation and tells you which ones apply to your AI system. Every answer points to the exact paragraph it came from, with a word-for-word quote you can check.

> **Not legal advice.** The output is a starting point. A qualified person must review it before it is used.

## The problem, in plain words

Companies that put AI into aircraft (for example, a camera system that helps pilots find the runway) have to follow two sets of rules:

- the **EU AI Act**, the European law on artificial intelligence, and
- the **EASA AI guidance**, published by the European Union Aviation Safety Agency.

Together these are more than 700 pages. Finding which paragraphs matter for one system takes experts days. A normal chatbot can answer faster, but it may invent rules or quote text that does not exist. In safety-critical aviation, that is not acceptable.

## What this assistant does

You describe your AI system in a sentence or two, for example:

> "Camera-based runway detection for landing guidance on a commercial aircraft. Deep learning object detector, assists the pilot, no autonomous control."

The assistant returns a **checklist of requirements**. Each item:

1. says the requirement in plain language,
2. names the source (document, article or section, page),
3. shows a short quote from that source, and
4. is **approved, rejected or edited by a human reviewer** before the checklist is final.

You can also ask direct questions, such as "What does the AI Act require for training data?". Questions outside AI regulation are politely refused, and if the documents do not contain an answer, the assistant says so instead of guessing.

## How it works

```mermaid
flowchart LR
    A["You describe<br/>your AI system"] --> B{"Is it about<br/>AI rules?"}
    B -- No --> R["Polite refusal"]
    B -- Yes --> C["Search the rulebooks<br/>(EU AI Act + EASA)"]
    C --> D["AI writes a draft<br/>checklist with quotes"]
    D --> E["Fact check:<br/>is every quote real?"]
    E -- "Quote not found" --> X["Item removed"]
    E -- "Quote verified" --> F["Human expert<br/>approves / edits / rejects"]
    F --> G["Final checklist<br/>+ audit record"]
```

Step by step:

1. **Scope check.** The assistant first decides whether the request is about AI regulation at all.
2. **Search.** It looks through the rulebooks in two ways at once: by exact words (good for ids like "Article 10") and by meaning (good for everyday questions). If the first search is weak, it rewrites the search and tries again. It also follows references, so when one article says "see Article 6", Article 6 is pulled in too.
3. **Draft.** A language model writes the checklist, and must quote the source for every item.
4. **Fact check.** A plain program (no AI) checks that every quote appears word for word in the cited paragraph. Items with a fake or wrong quote are removed and never shown as valid.
5. **Human review.** The process pauses. A reviewer approves, rejects or edits each item and can leave comments. The reviewer can also send the whole draft back for a new version.
6. **Final result.** The approved checklist is saved together with every reviewer decision, so it can be audited later.

### Technical view

```mermaid
flowchart TB
    subgraph Ingest["1. Ingestion (run once)"]
        S["Public sources<br/>AI Act HTML, EASA PDFs"] --> P["Parse by legal structure<br/>articles, paragraphs, objectives"]
        P --> J["chunks.jsonl<br/>about 2,200 chunks"]
    end
    subgraph Index["2. Search index"]
        J --> BM["BM25<br/>keyword search"]
        J --> V["Chroma<br/>vector search"]
    end
    subgraph Agent["3. LangGraph agent"]
        Q["scope_check"] --> PL["plan_queries"] --> RT["retrieve<br/>(BM25 + vectors, RRF fusion)"]
        RT --> GR["grade"]
        GR -- "too few hits" --> PL
        GR --> FR["follow_refs"] --> DR["draft (LLM)"]
        DR --> VC["verify_citations<br/>(deterministic)"]
        VC -- "most items fail" --> DR
        VC --> HR["human_review<br/>(pause)"]
        HR -- revise --> DR
        HR --> FN["finalize<br/>audit JSON"]
    end
    BM --> RT
    V --> RT
    UI["Streamlit UI / CLI"] <--> Agent
```

## Sources

Only public documents are used. They are downloaded by a script, not stored in this repository.

| Document | Status |
|---|---|
| EU AI Act, Regulation (EU) 2024/1689 | Law in force |
| EASA AI Concept Paper, Issue 02 | Published guidance |
| EASA AI Concept Paper, proposed Issue 03 | Proposal, not binding. Always labelled "proposed" in answers |

## Results so far

Measured on 40 test questions (drafted and reviewed, not yet verified by a human expert), mean of 3 runs:

| What was measured | Score |
|---|---|
| Correctly refuses or answers | 96% |
| Right source paragraph among what the AI read | 81% |
| Right source paragraph among the final citations | 71% |
| Quotes that were real before the fact check | 95% |
| Quotes shown to the user that are real | 100% (fake ones are removed) |

Details, findings and known limitations are in [docs/progress.md](docs/progress.md).

## Run it yourself

Requires Python 3.12 and an OpenAI API key (Groq or Gemini also work).

```
python -m venv .venv
.venv\Scripts\activate
pip install -e .[dev]
copy .env.example .env          # then add your API key
python scripts/download_sources.py
python -m compliance_assistant.ingest
streamlit run app.py
```

Command line instead of the web UI:

```
python -m compliance_assistant.agent "What does the AI Act require for data governance?"
python -m compliance_assistant.agent --checklist "Camera-based runway detection ..."
```

Tests: `pytest`

## Project layout

| Folder | What is inside |
|---|---|
| `scripts/` | Downloads the source documents |
| `src/compliance_assistant/ingest/` | Splits the documents into articles, paragraphs and objectives |
| `src/compliance_assistant/retrieval/` | Keyword search, meaning search and how they are combined |
| `src/compliance_assistant/agent/` | The step-by-step workflow shown above |
| `src/compliance_assistant/guardrails/` | The quote fact checker |
| `app.py` | Web interface for asking and reviewing |
| `eval/` | Test questions and scoring scripts |
| `tests/` | Automated tests |

## Limitations

- Test questions are not yet verified by a human expert, so scores are preliminary.
- Results vary between runs. The human review step is the safeguard.
- Some text in the proposed EASA Issue 03 PDF lost characters during extraction.
- This tool helps find relevant rules. It does not decide whether a system is compliant.
