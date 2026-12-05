# DocIntel — AI-powered document intelligence

A runnable AI Engineer take-home prototype implementing document ingestion, OCR, invoice extraction, financial validation, durable background processing, search, manual corrections and cross-format verification. This is a **single-instance local prototype**, not production-ready financial software.

## Quick start (Windows / Linux / macOS)

Prerequisites: Python 3.11–3.13, Tesseract OCR 5.x with English language data on PATH. Windows: install Tesseract and add its executable directory to PATH; Linux: `sudo apt-get install tesseract-ocr tesseract-ocr-eng`; macOS: `brew install tesseract`. Verify with `tesseract --version`.

```sh
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 for the React dashboard; http://127.0.0.1:8000/docs for Swagger UI; http://127.0.0.1:8000/openapi.json for the API schema. No Node installation or frontend build is needed: locally vendored React 16 UMD scripts enable offline demo operation. Replace them with a supported, reviewed modern React build before production.

Upload files from `evaluation/dataset/`, inspect status and review results. `digital_4.pdf` has a deliberate total mismatch. `digital_1.pdf` and `matching_copy.xlsx` have matching values; duplicate flags are expected. `broken.pdf` is an intentionally corrupt file to demonstrate retry. Record IDs appear in the review selector and search hits; compare two IDs in the verification panel.

### Optional LLM configuration

The default extractor is offline rules plus OCR. To enable the schema-validated hybrid path, set environment variables before starting uvicorn. PowerShell: `$env:LLM_API_KEY='your-key'`; Bash: `export LLM_API_KEY='your-key'`. Optional `LLM_MODEL` and `LLM_BASE_URL` configure an OpenAI-compatible provider. Data is sent to the configured provider only when explicitly enabled; obtain consent and configure contractual privacy controls before using confidential documents. The hybrid branch is not included in the measured evaluation (no credentials). The system prompt is in `app/extraction.py` and `docs/AI_DISCLOSURE.md`.

### Docker (optional, not exercised here)

`docker build -t docintel .` then `docker run --rm -p 127.0.0.1:8000:8000 -v docintel-data:/app/data docintel`. Docker build needs internet for dependencies. Run one application process; the durable SQLite queue recovery assumes one owning API instance.

## API

All data endpoints use optional `X-API-Key` header if `DOCINTEL_API_KEY` is set; enter the same key in dashboard connection settings. Health endpoint is public. The key is a single-instance demo control, not multi-tenant authorization.

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/health` | Health |
| POST | `/api/documents` | Multipart `files` (repeat field); accepted/rejected details |
| GET | `/api/documents?status=completed&limit=100&offset=0` | Filtered list |
| GET | `/api/documents/{id}` | Status, progress, records, history |
| GET | `/api/documents/{id}/results` | Extracted invoices, evidence, validation issues |
| PATCH | `/api/documents/{id}/records/{rid}` | Full invoice replacement with `version` and `reason` |
| POST | `/api/documents/{id}/retry` | Failed jobs only; immutable source reused |
| GET | `/api/search?q=advisory&mode=semantic` | Keyword or local semantic ranking |
| GET | `/api/compare?left=1&right=2` | Record-by-record verification across formats |

Upload example: `curl -F 'files=@evaluation/dataset/digital_1.pdf' -F 'files=@evaluation/dataset/matching_copy.xlsx' http://127.0.0.1:8000/api/documents`. HTTP 202 returns job IDs. Poll details until `completed` or `failed`. `completed` indicates pipeline success, not an automatically approved invoice. A `review_required` flag is based on validation. Money is serialized as decimal strings to avoid floating-point rounding errors. Missing values are JSON null; absent item lists are empty.

## Architecture and design decisions

See `docs/ARCHITECTURE.md`, `docs/architecture.svg`, `docs/schema.sql`, and `docs/database.svg`. Python consolidates OCR and extraction without a Node backend. SQLite WAL/FTS5 minimizes setup; two worker threads claim durable queued jobs atomically. A restart requeues abandoned processing jobs. Semantic search uses a small synonym lexicon + TF-IDF / latent semantic analysis; it is not a pretrained neural embedding model. Up to 5,000 recent records are ranked on demand; use pgvector + embeddings for production. Invoice grouping uses explicit invoice identifiers across pages and treats spreadsheet registers/sheets separately; complex layouts, multiple invoices on one page, continuation tables with repeated header variations and handwriting need additional work.

## Tests and measured evaluation

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
python scripts/evaluate.py
```

The evaluation uses deterministic synthetic ground truth; no real financial documents or credentialed LLM evaluation. See `evaluation/REPORT.md`, `metrics.json`, `per_document.csv`, `test_results.txt`, and `dataset/labels.json`. The evaluation tests a separate 1,000-page digital PDF. XLS support uses xlrd; xlrd/xlwt were unavailable in the isolated development environment and the legacy XLS test was skipped. With dependencies installed, rerun the test/evaluation to include the XLS fixture. Browser walkthrough instructions: `docs/WALKTHROUGH.md`.

## Security and limitations

UUID-based filenames, bounded uploads, parser limits, OCR timeout, no formula or macro execution, optional API key, parameterized SQL, non-HTML rendering of document text, optimistic concurrency, immutable uploaded files, revision history, and explicit unknowns. Limits are not a complete defense against resource-exhaustion or malicious native parser inputs. Spreadsheet limits are per sheet; PDF max pages defaults to 2,000. OCR is English-only by default. The parser uses heuristics and cannot promise accurate extraction on arbitrary documents. For deployment add SSO/RBAC, tenant isolation, TLS, malware scanning, encrypted object storage, OS-level parser sandboxing/quotas, secure audit logs, retention policies, observability, rate limits, modern React, hardened dependencies, distributed workers, database migrations, and representative labeled real-world evaluation. Never auto-post unreviewed records to financial systems.
