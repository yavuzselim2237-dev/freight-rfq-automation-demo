# Operations & Troubleshooting Runbook

## 1. Service Overview

`freight-rfq-automation-demo` is a deterministic, zero-dependency Python 3.11+ engine for multi-modal freight RFQ intake, compliance gating, margin protection, SHA-256 webhook deduplication, and structured audit logging. All bundled tariffs and sample datasets are **synthetic**.

## 2. Health Verification

### Test Suite Verification
```bash
python -B -m unittest discover -s tests -v
```

### Local WSGI Demo Server
```bash
PYTHONPATH=src python -B -m freight_rfq serve --host 127.0.0.1 --port 8080
```
Verify live status:
```bash
curl -s http://127.0.0.1:8080/health
```
Expected response includes `"status": "ok"` and `"audit_chain_valid": true`.

## 3. Routing Decision Triage Matrix

| Routing Decision | HTTP Status | Operational Meaning | Broker / Operator Action |
| :--- | :---: | :--- | :--- |
| `DRAFT_QUOTE_READY` | `200` | Valid payload, compliant cargo, margin `>= 25.00%`. | Review watermarked draft quote and comparison table before dispatching to shipper. |
| `MARGIN_ESCALATION_HOLD` | `200` | Client target quote is below carrier floor or yields `< 25.00%` gross margin. | Review `carrier_floor_usd` and `gross_margin_pct`; counter-offer or obtain pricing manager approval. |
| `COMPLIANCE_HUMAN_REVIEW` | `200` | Hazmat declaration, missing/out-of-band reefer setpoint (`< -30.0 C` or `> +25.0 C`), or unmapped trade lane. | Escalate to licensed Dangerous Goods / cold-chain specialist or manual carrier spot-rate desk. |
| `SECURITY_QUARANTINE` | `403` | NUL control byte or prompt-injection signature detected. | Do **not** auto-quote. Inspect `security_flags` and raw source webhook; block abusive caller if repeated. |
| `REJECTED_INVALID` | `422` | Missing required fields or invalid numeric/type inputs (`bool`, `NaN`, `Inf`, `<= 0`). | Inspect `missing_info.missing_required_fields` and `reasons`; request corrected RFQ payload from shipper. |

## 4. Persistence Maintenance & Recovery

### SQLite Idempotency Store (`SQLiteIdempotencyStore`)
- Uses `PRAGMA journal_mode=WAL` for crash safety and concurrent read/write performance.
- **Backup**: Use SQLite online backup (`sqlite3 state.sqlite3 ".backup state_backup.sqlite3"`) rather than copying raw files while open.
- **Recovery**: Stop the WSGI worker, restore the verified `.sqlite3` backup, restart, and check `GET /health`.

### Atomic JSON File Store (`JsonFileIdempotencyStore`)
- Writes to a unique sibling `.tmp` file before atomic `os.replace`.
- If a power loss leaves an orphan `.tmp` file, inspect and remove only unreferenced `.tmp` files; never delete the main JSON ledger without a backup.

### Hash-Chained Audit Trail (`AuditTrail`)
- Every evaluation appends a SHA-256 hash-chained JSONL entry (`prev_hash -> event_hash`).
- If `GET /v1/audit` reports `"chain_valid": false`, treat the JSONL log as tampered or truncated: freeze log rotation, preserve the file for forensic inspection, and restore from immutable archive storage.

## 5. Tariff & Policy Rollback

1. Revert configuration environment variables (`RFQ_MIN_GROSS_MARGIN_PCT`, etc.) or `DEFAULT_LANE_TARIFFS` changes via Git commit revert.
2. Re-run `python -B -m unittest discover -s tests -v` to confirm exact `Decimal` reconciliation and boundary assertions pass.
3. Re-run `python -B examples/run_benchmark.py` to confirm latency and throughput stay within SLA.
