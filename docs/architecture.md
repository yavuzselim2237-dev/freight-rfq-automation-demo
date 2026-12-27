# Technical Architecture Reference

## 1. Module Responsibilities

```text
src/freight_rfq/
├── __init__.py      # Public package exports and version
├── __main__.py      # `python -m freight_rfq` entrypoint
├── config.py        # Immutable RFQConfig, env loader, synthetic lane tariffs & transit table
├── security.py      # NUL/zero-width sanitization, prompt-injection scanner, strict Decimal parser
├── models.py        # Typed dataclasses: CostBreakdown, MissingInfoReport, QuoteComparison, AuditEvent, RFQEvaluationResult
├── storage.py       # SHA-256 idempotency key & stores (InMemory, Atomic JSON, SQLite WAL) + hash-chained AuditTrail
├── engine.py        # FreightRFQEngine: 6-stage fail-closed intake, compliance, pricing, margin guard & comparison
├── exporters.py     # Deterministic JSON and Markdown broker brief / batch summary renderers
├── api.py           # Zero-dependency WSGI application (create_wsgi_app) & local demo server
└── cli.py           # Command-line interface for batch evaluation and local WSGI serving
```

## 2. Deterministic Arithmetic Specification

All financial, weight, volume, and margin calculations use Python's `decimal.Decimal` with `ROUND_HALF_UP` quantization to 2 decimal places (`0.01`):

1. **Chargeable Units**:
   - `AIR_EXPRESS`: `max(weight_kg, volume_cbm * 167)` (`chg_kg`)
   - `OCEAN_LCL`: `max(volume_cbm, weight_kg / 1000, 1)` (`W/M`)
   - `OCEAN_FCL_20`, `OCEAN_FCL_40`, `ROAD_FTL`: integer `container_count` (`unit(s)`)
2. **Carrier Cost Floor**:
   - `freight_base = chargeable_units * base_lane_tariff`
   - `fuel_surcharge = freight_base * fuel_surcharge_rate` (default `8%`)
   - `reefer_surcharge = freight_base * reefer_surcharge_rate` if `reefer=True` else `0.00` (default `22%`)
   - `customs_fee = customs_clearance_fee_usd` if customs required (`DDP`/`DAP` or explicit flag) else `0.00` (default `$160.00`)
   - `doc_fee = doc_fee_usd` (default `$75.00`)
   - `carrier_floor = quantize_money(freight_base + fuel_surcharge + reefer_surcharge + customs_fee + doc_fee)`
3. **Target Quote & Margin Guard**:
   - `default_quote = quantize_money(carrier_floor / (1 - default_target_margin_pct / 100))` (default target `28.00%`)
   - If `client_target_quote_usd` is supplied:
     - If `client_quote < carrier_floor` -> `MARGIN_ESCALATION_HOLD`
     - Else `margin_pct = quantize_money(((client_quote - carrier_floor) / client_quote) * 100)`
     - If `margin_pct < min_gross_margin_pct` (default `25.00%`) -> `MARGIN_ESCALATION_HOLD`
     - Otherwise -> `DRAFT_QUOTE_READY`

## 3. Idempotency Canonicalization

`compute_idempotency_key(payload)` normalizes case and whitespace across 10 canonical identity fields (`external_ref`, `shipper_email`, `origin_port`, `destination_port`, `mode`, `incoterms`, `weight_kg`, `volume_cbm`, `container_count`, `client_target_quote_usd`), serializes with sorted keys and compact JSON separators, and prefixes the first 24 hex characters of SHA-256 with `rfq-`.

## 4. Audit Trail Hash Chaining

Each `AuditEvent` hashes its deterministic JSON body including `prev_hash` (starting from 64 zero hex digits `GENESIS_HASH`). Any post-hoc modification, deletion, or reordering of an entry in an append-only JSONL log immediately invalidates `AuditTrail.verify_chain()`.
