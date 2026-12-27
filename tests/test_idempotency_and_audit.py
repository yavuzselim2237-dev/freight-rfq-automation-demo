"""Tests for SHA-256 webhook idempotency stores (memory, JSON, SQLite) and hash-chained audit trail."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest

import tests  # noqa: F401

from freight_rfq import (
    AuditTrail,
    FreightRFQEngine,
    RFQConfig,
    SQLiteIdempotencyStore,
    compute_idempotency_key,
)


def _sample_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "external_ref": "IDEM-2026-01",
        "company_name": "Harbor Freighters [SYNTHETIC]",
        "shipper_email": "OPS@HARBOR.EXAMPLE",
        "origin_port": "rotterdam",
        "destination_port": "new_york",
        "mode": "ocean_fcl_20",
        "incoterms": "fob",
        "commodity": "Pumps",
        "weight_kg": "6000",
        "volume_cbm": "18.0",
    }
    payload.update(overrides)
    return payload


class TestIdempotencyAndAudit(unittest.TestCase):
    def test_canonical_sha256_idempotency_key_ignores_case_and_whitespace(self) -> None:
        k1 = compute_idempotency_key(_sample_payload())
        k2 = compute_idempotency_key(
            _sample_payload(
                shipper_email="  ops@harbor.example ",
                origin_port="ROTTERDAM ",
                destination_port=" NEW_YORK",
                mode="OCEAN_FCL_20",
                incoterms="FOB",
            )
        )
        self.assertTrue(k1.startswith("rfq-"))
        self.assertEqual(len(k1), 28)
        self.assertEqual(k1, k2)

    def test_json_file_idempotency_persists_across_restarts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            ledger_path = Path(tmpdir) / "ledger.json"
            eng1 = FreightRFQEngine(state_path=ledger_path)
            first = eng1.evaluate_rfq(_sample_payload())
            self.assertFalse(first.duplicate_suppressed)
            self.assertTrue(ledger_path.exists())

            eng2 = FreightRFQEngine(state_path=ledger_path)
            second = eng2.evaluate_rfq(_sample_payload())
            self.assertTrue(second.duplicate_suppressed)
            self.assertEqual(second.idempotency_key, first.idempotency_key)
            self.assertEqual(second.recommended_quote_usd, first.recommended_quote_usd)
            self.assertEqual(eng2.idempotency_count, 1)

    def test_sqlite_idempotency_persists_across_restarts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "rfq_state.sqlite3"
            with FreightRFQEngine(state_path=db_path) as eng1:
                first = eng1.evaluate_rfq(_sample_payload())
                self.assertFalse(first.duplicate_suppressed)
                self.assertEqual(eng1.idempotency_count, 1)

            with SQLiteIdempotencyStore(db_path) as store2:
                eng2 = FreightRFQEngine(store=store2)
                second = eng2.evaluate_rfq(_sample_payload())
                self.assertTrue(second.duplicate_suppressed)
                self.assertEqual(second.recommended_quote_usd, first.recommended_quote_usd)
                self.assertEqual(second.carrier_floor_usd, first.carrier_floor_usd)
                self.assertEqual(store2.count(), 1)

    def test_sqlite_concurrent_evaluations_are_thread_safe(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "concurrent.sqlite3"
            with FreightRFQEngine(state_path=db_path) as engine:
                payloads = [_sample_payload(external_ref=f"CONC-{i}") for i in range(40)]
                with ThreadPoolExecutor(max_workers=8) as pool:
                    results = list(pool.map(engine.evaluate_rfq, payloads))
                self.assertEqual(len(results), 40)
                self.assertTrue(all(r.routing_decision == "DRAFT_QUOTE_READY" for r in results))
                self.assertEqual(engine.idempotency_count, 40)
                self.assertTrue(engine.audit_trail.verify_chain())

    def test_audit_trail_jsonl_persistence_and_tamper_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            audit_path = Path(tmpdir) / "audit.jsonl"
            cfg = RFQConfig(audit_log_path=audit_path)
            engine = FreightRFQEngine(config=cfg)
            engine.evaluate_rfq(_sample_payload(external_ref="AUD-1"))
            engine.evaluate_rfq(_sample_payload(external_ref="AUD-1"))  # duplicate
            engine.evaluate_rfq(_sample_payload(external_ref="AUD-2", hazmat=True))

            self.assertTrue(audit_path.exists())
            reloaded = AuditTrail(log_path=audit_path)
            self.assertEqual(len(reloaded.events()), 3)
            self.assertTrue(reloaded.verify_chain())

            # Tamper with the persisted file and confirm verify_chain detects it
            tampered_text = audit_path.read_text(encoding="utf-8").replace("DRAFT_QUOTE_READY", "TAMPERED", 1)
            audit_path.write_text(tampered_text, encoding="utf-8")
            tampered_trail = AuditTrail(log_path=audit_path)
            self.assertFalse(tampered_trail.verify_chain())


if __name__ == "__main__":
    unittest.main(verbosity=2)
