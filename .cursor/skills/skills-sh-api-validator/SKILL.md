---
name: skills-sh-api-validator
description: Skill sourced from skills.sh for validating REST API endpoints, HTTP contracts, and CQRS payload integrity
source: https://skills.sh
license: MIT
---

# Skills.sh - REST API & CQRS Payload Validator

This skill is imported from the open-source **skills.sh** ecosystem to enforce strict API design, request/response validation, and CQRS payload hygiene across MedMetrics services.

## Guidelines & Capabilities

### 1. HTTP Status Codes & Error Semantics
- **200 OK**: For successful queries (Read operations) and status updates.
- **201 Created**: For newly recorded domain events (`BiomarkerRecorded`, etc.).
- **400 Bad Request**: When incoming JSON payloads miss required fields (`biomarker_name`, `value`, `unit`).
- **404 Not Found**: When querying a stream ID or biomarker ID that does not exist.
- **500 Internal Server Error**: Must always log the exact traceback without leaking DB credentials.

### 2. CQRS Payload Validation
When validating payloads for commands:
- Numeric biometric metrics (`value`) must be strictly cast to float.
- Timestamps must adhere to ISO 8601 (`YYYY-MM-DDTHH:MM:SSZ`).
- Payloads must never be mutated in-place; return fresh immutable event representations.

### 3. API Contract Auditing
Ensure every endpoint in `app.py`:
1. Supports `silent=True` JSON parsing to handle malformed input gracefully.
2. Returns standardized JSON responses (`{"status": "ok", ...}` or `{"error": "message"}`).
3. Reflects the latest projections state from the Event Store.

### 4. Lab Report PDF Endpoints
- `POST /api/lab-reports/parse` is a read. It returns **200** `{"status": "ok", "rows": [...], "unrecognized": [...]}`. It must not append events.
- **400** when the upload is missing, is not a PDF, has no text layer, or contains no row with `biomarker_name`, `value`, and `unit`.
- `POST /api/lab-reports/import` returns **201** `{"status": "ok", "report_id": "...", "biomarker_ids": [...]}` only after `LabReportImported` and one `BiomarkerRecorded` per accepted row.
- **400** when a row misses `biomarker_name`, `value`, or `unit`, or when a patient sends another patient's id.
- Parse JSON with `silent=True`. Cast `value` to float. Do not mutate the stored event payload in place.
