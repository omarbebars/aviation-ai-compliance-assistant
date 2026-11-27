# Aviation AI Compliance Assistant

Hybrid RAG over the EU AI Act (Regulation (EU) 2024/1689) and EASA AI guidance. It produces compliance checklists in which every item cites a source clause with a verified quote.

**Not legal advice.** Output must be reviewed by a qualified person.

Work in progress. See `PROJECT_BRIEF.md` for scope and `docs/progress.md` for status.

## Setup

```
python -m venv .venv
.venv\Scripts\activate
pip install -e .[dev]
copy .env.example .env
```
