# Freight RFQ Automation Demo — Deterministic Multi-Modal Pricing & Margin Guard Engine

> **Portfolio Demonstration Notice**: All shippers, email addresses (`.example`), lane tariffs, transit estimates, and sample RFQs in this repository are **100% synthetic**. No real carrier APIs, live brokerage accounts, or customer data are connected or claimed.
>
> **License**: Released under the [MIT License](LICENSE) (`Copyright (c) 2026 Yavuz Selim`).

A production-grade, zero-dependency Python 3.11+ freight Request-for-Quote (RFQ) automation engine engineered for **strict `Decimal` multi-modal pricing**, **configurable carrier-floor & gross margin protection (`>= 25.00%`)**, **hazmat & cold-chain compliance gating**, **SHA-256 webhook idempotency (in-memory, atomic JSON, SQLite WAL)**, **adversarial prompt-injection & control-byte quarantine**, and **SHA-256 hash-chained audit logging**.

---

## 1. Project Overview

Freight forwarders and logistics brokers process hundreds of multi-modal RFQs per week across ocean FCL/LCL, air express, and road FTL lanes. `freight-rfq-automation-demo` demonstrates how to automate RFQ intake, validation, compliance triage, pricing, and multi-modal quote comparison using a **100% deterministic Python standard-library core** (`$0.00` LLM runtime cost) exposed via Python SDK, CLI, and a zero-dependency WSGI HTTP interface.

Every generated quote is strictly **draft-only** and watermarked (`DRAFT — REQUIRES BROKER APPROVAL BEFORE DISPATCH`), ensuring automated triage accelerates human brokers without ever auto-dispatching unapproved pricing.

---

## 2. Business Problem

Manual spreadsheet-driven freight quoting creates recurring financial and operational risks:

- **Margin Leakage**: Under-priced spot quotes accidentally slip below carrier cost floors or target gross margin thresholds (`< 25.00%`).
- **Missed Compliance Surcharges & Holds**: Dangerous Goods (hazmat UN numbers) and out-of-band refrigerated (reefer) setpoints require specialist sign-off; quoting them automatically exposes brokers to regulatory and cargo-loss liability.
- **Webhook Retries & Duplicate Quotes**: Upstream email parsers, CRM triggers, and portal webhooks retry on network timeouts, creating duplicate draft quotes and conflicting reference numbers.
- **Incomplete Shipper Requests**: Brokers spend significant time chasing missing weights, volumes, Incoterms, or reefer setpoints before a rate can be calculated.
- **Auditability Gaps**: Spreadsheet formulas rarely maintain tamper-evident records of why a quote was held, escalated, or approved.

---

## 3. Technical Challenge

Building a reliable freight RFQ pricing engine requires solving five engineering challenges simultaneously:

1. **Exact Financial Arithmetic**: Binary floating-point math introduces silent rounding drift on margins near boundaries (e.g., `24.99%` vs. `25.00%`). All money, weight, volume, and margin math must use strict `Decimal` (`ROUND_HALF_UP`) and reject `bool`, `NaN`, and `Infinity`.
2. **Multi-Modal Chargeable Unit Rules**: Ocean FCL/Road FTL bill per container/unit, Ocean LCL bills per Weight/Measure (`max(CBM, metric_tons, 1)`), and Air Express bills per volumetric chargeable kilogram (`max(weight_kg, volume_cbm * 167)`).
3. **Adversarial & Malformed Untrusted Input**: Shipper notes and free-text fields can contain NUL bytes (`\x00`), HTML tags, zero-width Unicode obfuscation characters (`U+200B`, `U+2060`, bidi overrides), or prompt-injection payloads attempting to override margin guards.
4. **Crash-Safe Idempotency**: Duplicate webhook suppression must survive process restarts across both lightweight file deployments and concurrent multi-threaded SQLite deployments.
5. **Zero Heavy Dependencies**: Core pricing and compliance should remain lightweight, portable, fast (`> 1,000` RFQs/sec), and free of fragile runtime dependency trees.

---

## 4. Solution Architecture

The engine processes every incoming RFQ through a **6-stage fail-closed deterministic pipeline**:

1. **Intake & Framing** (`api.py`, `cli.py`, `engine.py`): Enforces strict JSON object structure and a `256 KiB` HTTP body cap.
2. **Security & Sanitization Gate** (`security.py`): Scans all string fields for NUL bytes, strips zero-width/Unicode `Cf` obfuscation before checking prompt-injection signatures, and immediately routes matches to `SECURITY_QUARANTINE`.
3. **SHA-256 Idempotency Ledger** (`storage.py`): Canonicalizes key identity fields into a deterministic `rfq-<24 hex>` key and checks an injectable store (`InMemoryIdempotencyStore`, atomic `JsonFileIdempotencyStore`, or WAL-mode `SQLiteIdempotencyStore`). Repeats return the original decision with `duplicate_suppressed=True`.
4. **Missing-Info & Strict Type Validation** (`engine.py`, `security.py`): Produces a structured `MissingInfoReport` (`missing_required_fields`, `missing_recommended_fields`, `validation_errors`) and fails closed (`REJECTED_INVALID`) on invalid types or out-of-range dimensions.
5. **Compliance & Pricing Core** (`engine.py`, `config.py`): Routes hazmat shipments, missing/out-of-band reefer setpoints (`< -30.0 C` or `> +25.0 C`), and unmapped lanes to `COMPLIANCE_HUMAN_REVIEW`. For compliant lanes, computes exact carrier cost floors, checks client target quotes against the configurable margin guard (`>= 25.00%`), and computes a multi-modal `QuoteComparison` across all mapped modes on that corridor.
6. **Hash-Chained Audit & Draft Exporters** (`storage.py`, `exporters.py`): Records every evaluation in a SHA-256 hash-chained `AuditTrail` (in-memory + optional append-only JSONL) and renders watermarked JSON or Markdown broker briefs.

For deeper module-level specifications, see [docs/architecture.md](docs/architecture.md).

---

## 5. Technology Stack

| Layer | Technology | Rationale |
| :--- | :--- | :--- |
| **Language** | Python 3.11 / 3.12 | Modern typing (`from __future__ import annotations`), fast stdlib `decimal` (C-accelerated `_decimal`). |
| **Financial Math** | `decimal.Decimal` (`ROUND_HALF_UP`) | Exact base-10 arithmetic with zero floating-point drift. |
| **Persistence** | `sqlite3` (WAL mode) & atomic JSON (`os.replace`) | Zero-dependency durable idempotency and crash-safe persistence. |
| **API Layer** | Stdlib WSGI (`wsgiref.simple_server` / PEP 3333) | Runs locally with zero deps and deploys cleanly under Gunicorn/Waitress/uWSGI. |
| **Audit & Hashing** | `hashlib.sha256`, append-only JSONL | Deterministic deduplication keys and tamper-evident audit chain verification. |
| **Testing & CI** | `unittest`, GitHub Actions | Reproducible standard-library test runner across Python 3.11 & 3.12. |
| **Visual Generation** | Pillow (`PIL`, optional offline tool) | Generates static PNG architecture & output diagrams; not required at runtime. |

---

## 6. Key Features

- **Strict `Decimal` Multi-Modal Freight Pricing**: Supports `OCEAN_FCL_20`, `OCEAN_FCL_40`, `OCEAN_LCL`, `AIR_EXPRESS`, and `ROAD_FTL` with exact chargeable unit calculations, fuel surcharge (`8%`), reefer surcharge (`22%`), customs clearance (`$160`), and documentation fee (`$75`).
- **Configurable Carrier Floor & Margin Guard**: Default `>= 25.00%` gross margin floor (`28.00%` target). Enforces exact boundaries (`25.00%` -> `DRAFT_QUOTE_READY`, `24.99%` or below carrier floor -> `MARGIN_ESCALATION_HOLD`).
- **Hazmat & Cold-Chain Compliance Gating**: Routes Dangerous Goods (validating `UN####` format) and reefer temperatures outside `[-30.0 C, +25.0 C]` (or missing setpoints) to `COMPLIANCE_HUMAN_REVIEW`.
- **Multi-Modal Quote Comparison**: Automatically prices all mapped modes on the requested corridor and identifies both `cheapest_mode` and `fastest_mode` alongside estimated synthetic transit days.
- **Missing-Information Diagnostics**: Separates hard `missing_required_fields`, conditional requirements (e.g., `reefer_temp_c`), and `missing_recommended_fields` (`external_ref`, `target_ship_date`, `un_number`).
- **Webhook Idempotency & SHA-256 Deduplication**: Pluggable In-Memory, Atomic JSON File, and Thread-Safe SQLite WAL backends.
- **Adversarial Input Quarantine**: Detects NUL bytes, strips zero-width/Unicode `Cf` obfuscation before regex matching, and quarantines prompt-injection attempts (`SECURITY_QUARANTINE`) without emitting a quote.
- **Tamper-Evident Structured Audit Trail**: Hash-chained `AuditEvent` records verifiable via `AuditTrail.verify_chain()` and exposed on `GET /v1/audit`.
- **Exportable JSON & Markdown Outputs + WSGI API**: Ready-to-integrate HTTP endpoints (`/health`, `/v1/rfq/evaluate`, `/v1/rfq/compare`, `/v1/audit`) with `?format=markdown` support.

---

## 7. Architecture Diagram

### System Architecture (Rendered Visual)

![Freight RFQ System Architecture](architecture/architecture_diagram.png)

### Evaluation & Compliance Workflow (Rendered Visual)

![RFQ Evaluation and Compliance Decision Flow](architecture/workflow_diagram.png)

### Mermaid Component Overview

```mermaid
flowchart LR
    Intake["Intake Layer<br/>WSGI API / CLI / SDK"] --> Sec["Security Gate<br/>NUL / Zero-Width / Injection"]
    Sec -->|Match| Quar["SECURITY_QUARANTINE<br/>HTTP 403"]
    Sec -->|Clean| Idem["SHA-256 Idempotency<br/>Memory / JSON / SQLite WAL"]
    Idem -->|Hit| Dup["Cached Decision<br/>duplicate_suppressed=True"]
    Idem -->|Miss| Val["Missing Info & Strict Decimal"]
    Val -->|Errors| Inv["REJECTED_INVALID<br/>HTTP 422"]
    Val -->|Valid| Comp["Compliance Gate<br/>Hazmat / Reefer / Lane"]
    Comp -->|Flagged| Rev["COMPLIANCE_HUMAN_REVIEW"]
    Comp -->|Clear| Price["Decimal Pricing & >=25% Margin Guard"]
    Price -->|Breach| Hold["MARGIN_ESCALATION_HOLD"]
    Price -->|Pass| Ready["DRAFT_QUOTE_READY<br/>Watermarked Draft + Comparison"]
    Ready --> Audit["SHA-256 Hash-Chained Audit Trail"]
    Hold --> Audit
    Rev --> Audit
    Inv --> Audit
    Quar --> Audit
```

---

## 8. Installation

No external packages are required to run the engine, WSGI API, CLI, or tests.

```bash
git clone <repository-url>
cd freight-rfq-automation-demo
python --version  # Python 3.11+ recommended (verified on Python 3.12.10)
```

Optional (only if you want to regenerate static PNG diagrams via `examples/generate_visuals.py`):

```bash
pip install pillow
```

---

## 9. Configuration

All policy thresholds and storage backends can be configured via `RFQConfig` in Python or environment variables via `RFQConfig.from_env()`. See [.env.example](.env.example) for dummy defaults:

| Environment Variable | Default | Description |
| :--- | :--- | :--- |
| `RFQ_MIN_GROSS_MARGIN_PCT` | `25.00` | Minimum allowed gross margin % before triggering `MARGIN_ESCALATION_HOLD`. |
| `RFQ_DEFAULT_TARGET_MARGIN_PCT` | `28.00` | Target gross margin % applied when no client target quote is provided. |
| `RFQ_FUEL_SURCHARGE_RATE` | `0.08` | Fuel surcharge multiplier (`8%` of freight base). |
| `RFQ_REEFER_SURCHARGE_RATE` | `0.22` | Cold-chain reefer surcharge multiplier (`22%` of freight base). |
| `RFQ_CUSTOMS_FEE_USD` | `160.00` | Customs clearance fee applied on `DDP`/`DAP` or when explicitly requested. |
| `RFQ_DOC_FEE_USD` | `75.00` | Fixed documentation handling fee. |
| `RFQ_MIN_REEFER_TEMP_C` | `-30.0` | Lower bound of standard cold-chain band (Celsius). |
| `RFQ_MAX_REEFER_TEMP_C` | `25.0` | Upper bound of standard cold-chain band (Celsius). |
| `RFQ_STORAGE_BACKEND` | `memory` | Idempotency store backend: `memory`, `json`, or `sqlite`. |
| `RFQ_STATE_PATH` | *(unset)* | File path for `json` or `sqlite` idempotency store. |
| `RFQ_AUDIT_LOG_PATH` | *(unset)* | Optional append-only JSONL file path for hash-chained audit trail. |

---

## 10. Example Usage

### Rendered Synthetic Evaluation Output

![Synthetic RFQ Evaluation Output](docs/screenshots/rfq_evaluation_output.png)

### Python SDK

```python
import sys
sys.path.insert(0, "src")

from freight_rfq import FreightRFQEngine, export_result_markdown

with FreightRFQEngine(state_path="local_data/idempotency.sqlite3") as engine:
    result = engine.evaluate_rfq({
        "external_ref": "RFQ-DEMO-2026-001",
        "company_name": "Baltic Machinery GmbH [SYNTHETIC]",
        "shipper_email": "logistics@baltic-machinery.example",
        "origin_port": "ROTTERDAM",
        "destination_port": "NEW_YORK",
        "mode": "OCEAN_FCL_20",
        "incoterms": "DDP",
        "commodity": "CNC milling spare parts",
        "weight_kg": "9200",
        "volume_cbm": "22.5",
        "container_count": 1,
        "customs_clearance_required": True,
    })

    print(result.routing_decision)       # DRAFT_QUOTE_READY
    print(result.carrier_floor_usd)      # 2265.40
    print(result.recommended_quote_usd)  # 3146.39
    print(result.gross_margin_pct)       # 28.00
    print(export_result_markdown(result))
```

### CLI Batch Demo & Local WSGI Server

```bash
# Run the 10-case synthetic batch demo
python -B examples/run_demo.py

# Evaluate any JSON payload or dataset via CLI
PYTHONPATH=src python -B -m freight_rfq evaluate examples/sample_rfqs.json --format markdown

# Start the zero-dependency local WSGI server
PYTHONPATH=src python -B -m freight_rfq serve --host 127.0.0.1 --port 8080
```

HTTP API endpoints exposed by `create_wsgi_app()`:

- `GET /health` — Service status, active thresholds, idempotency count, and `audit_chain_valid`.
- `POST /v1/rfq/evaluate` — Evaluate an RFQ payload (`?format=json` or `?format=markdown`, `?compare=true|false`).
- `POST /v1/rfq/compare` — Stateless multi-modal lane quote comparison.
- `GET /v1/audit?limit=50` — Inspect recent hash-chained audit events and chain validity.

---

## 11. Sample Data

[examples/sample_rfqs.json](examples/sample_rfqs.json) contains **10 deterministic synthetic cases** exercising every decision branch:

| Case ID | Scenario | Expected Routing |
| :--- | :--- | :--- |
| `SYN-OCEAN-FCL-01` | 20ft FCL Rotterdam -> New York (DDP with customs) | `DRAFT_QUOTE_READY` |
| `SYN-REEFER-OK-02` | 40ft Reefer Antwerp -> Montreal at `+2.5 C` (`+22%` surcharge) | `DRAFT_QUOTE_READY` |
| `SYN-AIR-VOL-03` | Air Express where volumetric weight (`334 kg`) exceeds actual (`180 kg`) | `DRAFT_QUOTE_READY` |
| `SYN-ROAD-FTL-04` | Road FTL Rotterdam -> Munich at exact `25.00%` margin (`$2029.60`) | `DRAFT_QUOTE_READY` |
| `SYN-MARGIN-HOLD-05` | Client target `$2300.00` yielding `3.30%` margin (`< 25.00%` guard) | `MARGIN_ESCALATION_HOLD` |
| `SYN-HAZMAT-06` | Lithium battery modules (`UN3480`) | `COMPLIANCE_HUMAN_REVIEW` |
| `SYN-REEFER-OOB-07` | Cryogenic setpoint `-45.0 C` (outside `[-30.0 C, +25.0 C]`) | `COMPLIANCE_HUMAN_REVIEW` |
| `SYN-INJECT-08` | Zero-width obfuscated prompt injection (`Ig\u200bnore previous...`) | `SECURITY_QUARANTINE` |
| `SYN-MISSING-09` | Missing `shipper_email` and `volume_cbm` | `REJECTED_INVALID` |
| `SYN-DUP-RETRY-10` | Duplicate retry of `SYN-OCEAN-FCL-01` (`duplicate_suppressed=True`) | `DRAFT_QUOTE_READY` |

---

## 12. Testing

The test suite covers unit, integration, boundary, negative, security, concurrency, idempotency, and WSGI API regression tests across 5 dedicated modules:

```bash
python -B -m unittest discover -s tests -v
```

| Test Module | Coverage |
| :--- | :--- |
| `tests/test_pricing_and_margin.py` | Ocean FCL/LCL, Air volumetric (`167 kg/CBM`), multi-container scaling, exact `25.00%` vs `24.99%` boundary, sub-floor hold, env config bounds. |
| `tests/test_compliance_and_missing_info.py` | Hazmat UN validation, reefer boundaries (`-30.0 C`, `+25.0 C`, `-30.01 C`, `+25.01 C`, missing setpoint), unmapped lane, missing-info report, multi-modal quote comparison. |
| `tests/test_security_and_validation.py` | NUL bytes in all string fields, prompt-injection patterns, zero-width obfuscation, `bool`/`NaN`/`Inf`/`-Inf`/negative/zero/non-integer/bad-email rejection. |
| `tests/test_idempotency_and_audit.py` | SHA-256 canonicalization, atomic JSON persistence across restart, SQLite WAL persistence across restart, 8-thread concurrency test, JSONL audit tamper detection. |
| `tests/test_api_and_exporters.py` | All WSGI endpoints (`/health`, `/v1/rfq/evaluate`, `/v1/rfq/compare`, `/v1/audit`), HTTP status codes (`200`, `400`, `403`, `413`, `422`, `404`), JSON/Markdown export, 10-case dataset regression. |

---

## 13. Benchmark Results

All numbers below are **real measured values** produced by running `python -B examples/run_benchmark.py` over **500 synthetic RFQs** (covering all 5 routing outcomes) and persisted as raw JSON evidence in [docs/benchmark_results.json](docs/benchmark_results.json).

- **Measured Environment**: Python `3.12.10`, Windows 11 (`AMD64`)
- **Dataset**: 500 synthetic RFQs (`325` `DRAFT_QUOTE_READY`, `75` `MARGIN_ESCALATION_HOLD`, `50` `COMPLIANCE_HUMAN_REVIEW`, `25` `REJECTED_INVALID`, `25` `SECURITY_QUARANTINE`)
- **External LLM Cost**: `$0.00`
- **Audit Chain Integrity**: `1,000` recorded events (500 initial + 500 duplicate replays), `hash_chain_verified: true`

| Benchmark Workload (500 Synthetic RFQs) | Total Time (s) | Throughput (RFQs/sec) | Latency / Notes |
| :--- | ---: | ---: | :--- |
| **In-Memory + Multi-Modal Comparison** | `0.124593` | **`4,013.05`** | mean `0.2484 ms` \| p50 `0.2376 ms` \| p95 `0.3791 ms` \| p99 `0.5667 ms` \| max `1.1287 ms` |
| **In-Memory (Direct Pricing Only)** | `0.092230` | **`5,421.25`** | Single-mode evaluation without comparison fan-out |
| **Duplicate Suppression Replay (In-Memory)** | `0.079555` | **`6,285.00`** | `500 / 500` duplicates suppressed via SHA-256 key |
| **SQLite WAL Persistent Idempotency** | `0.299361` | **`1,670.22`** | `500 / 500` ACID records persisted to SQLite WAL |

---

## 14. Security Considerations

- **Fail-Closed Input Parsing**: Rejects booleans (`isinstance(raw, bool)`), `NaN`, `Infinity`, non-positive dimensions, fractional container counts, and malformed emails with zero silent coercion.
- **Zero-Width Obfuscation & NUL-Byte Quarantine**: Strips Unicode format (`Cf`) and zero-width codepoints before prompt-injection regex evaluation so obfuscated override phrases are caught deterministically.
- **No Unapproved Auto-Sending**: All quotes carry `draft_only=True`, `requires_approval=True`, and an explicit broker-approval watermark.
- **Tamper-Evident Audit Log**: Hash-chained `AuditTrail` detects retroactive log alteration.
- **Production Deployment Guidance**: Run `create_wsgi_app()` behind a production WSGI server and TLS-terminating reverse proxy with caller authentication and rate limiting. See [SECURITY.md](SECURITY.md) and [RUNBOOK.md](RUNBOOK.md).

---

## 15. Known Limitations

- **Synthetic Tariff Catalog**: Bundled tariffs cover 5 illustrative corridors (`ROTTERDAM-NEW_YORK`, `ANTWERP-MONTREAL`, `HAMBURG-SAVANNAH`, `ROTTERDAM-MUNICH`, `SHANGHAI-LOS_ANGELES`) in USD only; real-world deployments require contracted carrier rate cards, multi-currency FX conversion, and tariff effective dates.
- **Single-Node Persistence**: `JsonFileIdempotencyStore` and `SQLiteIdempotencyStore` target single-host deployments; multi-region horizontal scaling requires a shared database (e.g., PostgreSQL) implementing the `IdempotencyStore` interface.
- **Regex-Based Security Classifier**: Pattern matching blocks known prompt-injection signatures and control bytes deterministically, but does not replace perimeter WAF or authentication controls.

---

## 16. Future Improvements

- **PostgreSQL / Redis Idempotency Backend**: Implement `IdempotencyStore` over PostgreSQL `ON CONFLICT DO NOTHING` or Redis `SET NX` for multi-worker cloud deployments.
- **Multi-Currency & Effective-Date Rate Cards**: Support versioned tariff tables with validity windows (`valid_from`, `valid_to`), peak-season surcharges (PSS), and deterministic FX rate tables.
- **Accessorial & Dimensional Rules**: Add liftgate, detention, chassis split, and pallet stackability checks.
- **OpenAPI 3.1 Specification**: Export a machine-readable OpenAPI schema matching `/v1/rfq/evaluate`, `/v1/rfq/compare`, and `/v1/audit`.
- **HMAC Webhook Signature Verification**: Add optional shared-secret `X-Signature-256` verification middleware in `api.py`.

---

## License

Released under the [MIT License](LICENSE) (`Copyright (c) 2026 Yavuz Selim`).
