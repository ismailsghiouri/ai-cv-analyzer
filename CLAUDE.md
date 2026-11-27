# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Project overview

**AI CV Analyzer** is a portfolio project. A user uploads their CV (PDF or DOCX) and pastes a job offer. The app returns:

1. **Skills found**: skills from the job offer that appear in the CV
2. **Missing skills**: skills the job offer requires that the CV lacks
3. **Match score**: an integer from 0 to 100
4. **Recommendations**: concrete suggestions to improve the CV for this offer
5. **Likely interview questions**: questions tailored to the CV and the offer

## Architecture

A monorepo orchestrated with `docker-compose`.

```
/
├── backend/            # Python 3.11 · FastAPI
├── frontend/           # Next.js 14 (App Router) · TypeScript · Tailwind · shadcn/ui
├── docker-compose.yml
└── CLAUDE.md
```

### Backend (`/backend`)

- **Python 3.11**, **FastAPI**
- **pdfplumber**: text extraction from PDF files
- **python-docx**: text extraction from DOCX files
- **spaCy**: NLP preprocessing and skill/entity extraction
- **sentence-transformers**: embeddings for semantic matching between CV and job offer (feeds the match score)
- **Anthropic SDK**: LLM calls for recommendations and interview questions

Analysis pipeline (target design):

```
upload (PDF/DOCX) ──► text extraction ──► spaCy skill extraction ─┐
job offer (text)  ──────────────────────► spaCy skill extraction ─┤
                                                                  ├─► matching (sentence-transformers)
                                                                  │      ├─ skills found / missing
                                                                  │      └─ match score 0-100
                                                                  └─► Claude (Anthropic SDK)
                                                                         ├─ recommendations
                                                                         └─ interview questions
```

Guidelines:
- Keep extraction, NLP, scoring, and LLM logic in separate modules (services), with thin FastAPI routes.
- Define request/response schemas with **Pydantic v2** models; the API contract lives there.
- Ask Claude for structured output (JSON validated against a Pydantic model), never parse free text.
- Load spaCy and sentence-transformers models once at startup, not per request.
- Validate uploads: allowed types (PDF, DOCX only) and a maximum file size.
- The Anthropic API key comes from the `ANTHROPIC_API_KEY` environment variable. Never hard-code or commit secrets.

### Frontend (`/frontend`)

- **Next.js 14** with the **App Router** (`app/` directory)
- **TypeScript** in strict mode
- **Tailwind CSS** + **shadcn/ui** components (add them with the shadcn CLI, don't hand-copy)
- Calls the backend through a single typed API client; the backend URL comes from `NEXT_PUBLIC_API_URL`.
- API response types mirror the backend Pydantic schemas.

## Conventions

### Language
- **Code in English**: identifiers, comments, docstrings, commit messages, API fields, logs.
- **UI in French**: every string shown to the end user (labels, buttons, errors, results) is in French.
- LLM prompts may be written in English but must request output in French when it is shown to the user.

### Strict typing
- **Python**: type hints on every function signature and public attribute. Code must pass `mypy --strict`. No untyped `Any` unless justified with a comment.
- **TypeScript**: `"strict": true` in `tsconfig.json`. No `any`; prefer `unknown` plus narrowing. No `@ts-ignore`.

### Tests
- **Backend**: `pytest` (with `pytest-asyncio` / FastAPI `TestClient` for endpoints). Tests live in `backend/tests/`, mirroring the source layout.
- Mock the Anthropic API in tests; tests must never make real network calls.
- Every new feature or bug fix comes with tests.

### Code quality
- Python: `ruff` for linting and formatting, `mypy --strict` for types.
- TypeScript: `eslint` + `prettier`, `tsc --noEmit` for types.

## Useful commands


### Whole stack (Docker)

```bash
docker compose up --build        # build and start backend + frontend
docker compose down              # stop everything
docker compose logs -f backend   # follow backend logs
```

### Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt     # runtime + test/lint tools
python -m spacy download en_core_web_sm   # plus fr_core_news_sm for French CVs

uvicorn app.main:app --reload --port 8000   # dev server, docs at http://localhost:8000/docs

pytest                           # run tests
pytest --cov=app                 # tests with coverage
python -m eval.eval              # match score evaluation on labelled CV/offer pairs (eval/)
ruff check . && ruff format .    # lint + format
mypy --strict app                # type check
```

### Frontend

```bash
cd frontend
npm install
npm run dev                      # dev server at http://localhost:3000
npm run build                    # production build
npm run lint                     # eslint
npx tsc --noEmit                 # type check
npx shadcn@latest add <component>   # add a shadcn/ui component
```

## Environment variables

| Variable              | Used by  | Purpose                          |
|-----------------------|----------|----------------------------------|
| `ANTHROPIC_API_KEY`   | backend  | Anthropic API authentication     |
| `NEXT_PUBLIC_API_URL` | frontend | Backend base URL                 |

Keep real values in `.env` (git-ignored) and document them in `.env.example`.
