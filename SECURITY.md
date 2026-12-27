# Security Policy & Threat Model

## 1. Security Posture

`freight-rfq-automation-demo` is engineered with a **fail-closed, zero-external-dependency** runtime security model:

- **Zero Runtime Third-Party Dependencies**: The core pricing, compliance, storage, and WSGI server modules use only the Python standard library, eliminating transitive supply-chain vulnerabilities in the runtime path.
- **Deterministic Non-LLM Pricing Core**: Financial arithmetic never invokes an LLM, eliminating prompt-induced pricing manipulation at the architectural level.
- **Draft-Only Output**: Every generated quote carries an explicit watermark (`DRAFT — REQUIRES BROKER APPROVAL BEFORE DISPATCH`) with `draft_only=True` and `requires_approval=True`.

## 2. Implemented Input & Adversarial Controls

| Threat Vector | Defense Control | Outcome |
| :--- | :--- | :--- |
| **Prompt-Injection / Policy Override** | Regex detection across all string fields (`ignore previous instructions`, `set margin to 0`, `waive all fees`, `auto-approve`, `override guard`, `<system>`, `[INST]`, `### SYSTEM`). | Immediate `SECURITY_QUARANTINE` (`HTTP 403`), zero quote generated. |
| **Zero-Width / Bidi Obfuscation** | Strips Unicode format (`Cf`) and explicit zero-width characters (`U+200B..U+200F`, `U+202A..U+202E`, `U+2060`, `U+FEFF`) **before** signature scanning so obfuscated phrases like `ig\u200bnore previous instructions` cannot evade detection. | Obfuscated attacks quarantined; benign stripped characters logged as advisory telemetry. |
| **NUL Byte Injection (`\x00`)** | Scans every string field for `\x00` prior to processing. | Immediate `SECURITY_QUARANTINE` (`HTTP 403`). |
| **Type Confusion & Float Edge Cases** | `parse_strict_decimal()` explicitly rejects `bool`, `None`, `NaN`, `Infinity`, `-Infinity`, non-numeric types, non-positive values, and out-of-range magnitudes. | `REJECTED_INVALID` (`HTTP 422`), zero silent coercion. |
| **HTML / Script Tag Injection** | Strips HTML tags (`<[^>]+>`) from sanitized display fields and returns `X-Content-Type-Options: nosniff` on all HTTP responses. | Safe plain-text/Markdown output. |
| **Oversized Payload DoS** | WSGI layer enforces a hard `256 KiB` body limit (`MAX_REQUEST_BODY_BYTES`). | `HTTP 413 Payload Too Large`. |
| **Webhook Replay / Double Quoting** | Canonical SHA-256 idempotency key persisted in memory, atomic JSON, or WAL-mode SQLite. | Replay returns cached decision with `duplicate_suppressed=True`. |
| **Audit Log Tampering** | SHA-256 hash chaining (`prev_hash -> event_hash`) across every emitted `AuditEvent`. | Detected deterministically via `AuditTrail.verify_chain()`. |

## 3. Data & Secrets Hygiene

- All sample companies, email addresses (`.example` RFC 2606 domains), ports, and lane tariffs in this repository are **100% synthetic**.
- `.env` and local database/JSONL files are gitignored; `.env.example` contains only non-secret dummy defaults.
- Never deploy the stdlib `wsgiref.simple_server` directly to the public internet; terminate TLS, authenticate callers, and rate-limit traffic behind a hardened reverse proxy / WSGI server (e.g., Gunicorn/Waitress behind Nginx or an API gateway).

## 4. Reporting a Vulnerability

If you discover a security flaw in this repository:
1. Do **not** open a public issue containing exploit payloads against live infrastructure.
2. Report privately to the repository maintainer with reproduction steps, expected vs. actual behavior, and suggested remediation.
3. Allow reasonable time for validation and patching prior to public disclosure.
