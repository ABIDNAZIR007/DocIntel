# Architecture and database

![System architecture](architecture.svg)

1. The browser submits a batch of multipart uploads to FastAPI. Each accepted file is saved under a random UUID and SHA-256 metadata is persisted; an atomic job status record is queued. Rejected files receive a per-file error.
2. Workers atomically claim jobs, update progress, use PyMuPDF for page-wise digital extraction or Tesseract OCR for scanned pages/frames, openpyxl/xlrd for Excel, and csv.reader for CSV. Row and page limits bound the workload. Text is grouped into invoice records using explicit identifiers.
3. The extraction layer applies label-aware rules and an optional LLM pass with schema validation and conservative evidence checks. Ambiguity becomes null rather than an invented value. OCR confidence warnings trigger review.
4. Decimal-based validation checks required fields, non-negative values, currency, line amount arithmetic, subtotal, and total. Duplicate keys use normalized supplier + invoice number. Duplicate copies are flagged, not deleted. The verification endpoint compares any two records (PDF–PDF, PDF–Excel, or other format), distinguishing match, mismatch, unknown.
5. One SQLite transaction commits records, validation issues, search indexes and final job status. Manual edits use a version check, preserve previous/current JSON, reason and history, and re-run validation and duplicate checks. Search uses FTS5 and on-demand LSA/synonym similarity.

![Database schema](database.svg)

The canonical SQL is `schema.sql`. JSON columns store typed invoice values, evidence and issues; `documents` owns job state, `records` stores one extracted invoice, `history` stores lifecycle events, `corrections` stores revisions, and FTS5 indexes original and corrected data. One document may contain multiple invoices. `invoice_key` is an indexed, non-unique business key for duplicate detection.

## State machine

`queued → processing → completed` or `queued → processing → failed → queued (retry)`. Startup recovers abandoned `processing` jobs to `queued`. A completed record can require manual review. Reprocessing failed jobs keeps the original immutable file. Job recovery assumes single API process; worker lease/heartbeat and idempotent external queue are production improvements.

## 1,000-page and high-volume approach

Page-wise OCR rasterization avoids holding all page images in RAM. Extracted text is capped, then grouped and persisted; the prototype retains bounded text units in memory. OCR is CPU-intensive: a 1,000-page scanned workload is not comparable to the digital PDF benchmark. In production, use streaming chunked staging, page-level tasks, object storage, PostgreSQL/pgvector, Redis/Celery, retry backoff and dead-letter queue. Scale workers independently and benchmark throughput, memory and p95 latency on a representative scan corpus. Compare invoice registers by a supplier/invoice-number join for bulk reconciliation; current comparison is explicit record-pair selection.
