# ADR 007 (E7): Background Queue Choice (Celery + Redis vs Arq)

- **Status:** Accepted (Celery 5.7 + Redis + Flower)
- **Date:** 2026-12-11

## Context
DocFlow requires reliable retries with exponential backoff, worker-loss redelivery (`acks_late=True`, `task_reject_on_worker_lost=True`), operational monitoring (Flower), and sync/blocking CPU-bound work (PyMuPDF, pdfplumber, Tesseract OCR).

## Decision
Use **Celery 5.7** with Redis broker and **Flower** monitoring rather than switching to Arq.

## Rationale
- Parsing PDFs and running Tesseract OCR are CPU/C-extension bound, matching Celery's prefork/worker model cleanly without blocking an asyncio event loop.
- Celery + Flower provides built-in backoff retries, dead-letter error recording in `jobs`, and aligns directly with standard industry requirements.
