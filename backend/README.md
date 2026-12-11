# Candidate Sourcing — Backend

FastAPI + SQLAlchemy 2 + psycopg 3, on Prisma Postgres. Separate from the frontend;
the browser reaches it through `/api/*`.

Current state: **full database schema** plus **steps 1 and 2** of the ingestion build plan
(upload API and text extraction check). LLM extraction, saving candidates,
embeddings and the worker loop come next.

## Setup (once)

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env          # then fill in DATABASE_URL and DEFAULT_TENANT_ID
```

`DATABASE_URL` is the Prisma Postgres connection string with connection pooling **off**.

## Create the database (once)

```bash
alembic upgrade head                 # extensions, 16 tables, indexes, row-level security, functions
python -m scripts.setup_organization # chunk partition (HNSW + BM25) for DEFAULT_TENANT_ID
python -m scripts.check_database     # versions, tables, indexes, RLS, partition: should end "All checks passed."
python -m scripts.seed_reference_data   # skills (+ spellings), locations, institutions
python -m scripts.generate_contact_keys # prints 2 keys for .env: encrypt + hash phones/emails (once!)
```

Schema changes later: change the model in `app/models/`, then add a new migration
(`alembic revision -m "what changed"`); never edit `0001`.

Row-level security is on. The Prisma login is a superuser (which Postgres never limits), so every app
transaction first switches to Prisma's limited `prisma_application` role and runs
`set_config('app.tenant_id', <org id>, true)` (done automatically in `app/database.py`).
Without it, queries on organization tables return no rows.

## Run

```bash
uvicorn app.main:app --reload --port 8000     # API
python -m app.ingestion.worker      # worker: queued uploads -> saved candidates (keep running)
```

The worker processes uploads in the background: text (with OCR) -> AI extraction
(real-time OpenAI call) -> validation -> saved candidate. `--once` processes what is
waiting and exits. To test saving without paying for AI calls again, run
`python -m scripts.reuse_pilot_extractions` first: it reuses the pilot JSON results.

Then start the frontend (`cd frontend && npm run dev`) and open the Import candidates page.
Uploaded files are stored in `backend/storage/` (set `STORAGE_BACKEND=s3` and `S3_BUCKET` for S3).

## Pilot: check text extraction on 10 resumes

Put the 10 pilot resumes in a folder (not inside the repo; they contain personal data), then:

```bash
python -m scripts.check_text_extraction C:\path\to\pilot_resumes
```

It prints pages, characters and warnings per file and writes each extracted text to
`extraction_check/<file>.txt` plus `extraction_check/report.csv`. Open each `.txt` next to
the original resume and check: nothing missing, reading order in two-column layouts, table rows,
symbols (C++, C#, .NET), and that the scanned PDF is reported as `no_text_layer`.

## Tests

```bash
python -m pytest
```

Tests generate their own PDFs and DOCX files and run the API against an in-memory SQLite
database, so they need no network, database or real resumes. The migration SQL is checked
with the real Postgres parser (pglast), and against the models, so drift is caught early.

## API (so far)

| Method | Path | What it does |
|---|---|---|
| POST | `/api/ingestion/runs` | Upload PDF/DOCX/ZIP files (multipart field `files`); returns `202` with the run |
| GET | `/api/ingestion/runs` | 20 most recent imports |
| GET | `/api/ingestion/runs/{id}` | One import with every file, its status, message and warnings |
| GET | `/api/resumes/{id}/file` | Download the original file |
| GET | `/api/resumes/{id}/text` | Extracted text (404 until the worker has extracted it) |
| GET | `/api/health` | Liveness check (no database query) |

## Layout

```
app/
  main.py                        FastAPI app, CORS, routers
  core/                          shared by every feature
    config.py                    settings from environment / .env
    database.py                  app + admin connections; app runs as prisma_application with app.tenant_id
    file_storage.py              local folder or S3
    contact_crypto.py            encrypt / hash candidate phones and emails
  models/                        one file per database table (skill.py, candidate.py, resume_file.py, ...)
    column_types.py              shared column types and foreign-key helpers
  candidates/
    routes.py                    candidate profile API (decrypts contacts, writes audit_log)
  ingestion/                     upload -> file -> text -> AI -> checked data -> saved candidate
    routes.py                    API endpoints, their response shapes, Import page messages
    upload.py                    upload checks (size, real type), ZIP expansion, duplicates, batched inserts
    extractor.py                 PDF / DOCX / DOC / RTF -> text (DOC and RTF via LibreOffice)
    ocr.py                       RapidOCR: scanned PDF pages, pictures in PDFs and Word files
    parser.py                    AI step: JSON schema, prompt, OpenAI call (same request for the Batch API)
    validator.py                 strict checks on the AI's answer
    normalizer.py                skill / location / college ids, job durations, total experience
    saver.py                     duplicate-person check + saving all candidate rows in one transaction
    worker.py                    background worker: queued -> text -> AI -> saved, with retries
  search/                        finding candidates (next phase)
migrations/                      Alembic
  versions/0001_initial_schema.py, 0002_accept_doc_and_rtf_resumes.py
  sql/0001_*.sql                 exact SQL of the first migration (tables SQL generated from models, frozen)
scripts/
  setup_organization.py          create an organization's chunk partition
  check_database.py              verify the database after migrating
  check_s3.py                    test S3 write and read
  check_text_extraction.py       pilot: text from a folder of resumes
  list_openai_models.py          models your OpenAI key can use
  check_ai_extraction.py         pilot: AI extraction of a folder of resumes -> extraction_check/*.json
tests/                           pytest suite
```
