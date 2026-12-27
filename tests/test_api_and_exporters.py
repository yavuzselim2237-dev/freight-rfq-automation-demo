"""Integration & regression tests for the WSGI API, exporters, and synthetic sample dataset."""
from __future__ import annotations

import io
import json
from pathlib import Path
import unittest

import tests  # noqa: F401

from freight_rfq import (
    FreightRFQEngine,
    create_wsgi_app,
    export_batch_summary_markdown,
    export_result_json,
    export_result_markdown,
)


def _call_wsgi(app, method: str, path: str, *, body: bytes = b"", query: str = "") -> tuple[str, dict[str, str], bytes]:
    captured: dict[str, object] = {}

    def start_response(status: str, headers: list[tuple[str, str]]) -> None:
        captured["status"] = status
        captured["headers"] = {k.lower(): v for k, v in headers}

    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": query,
        "CONTENT_LENGTH": str(len(body)) if body else "",
        "wsgi.input": io.BytesIO(body),
    }
    chunks = b"".join(app(environ, start_response))
    return str(captured["status"]), dict(captured["headers"]), chunks  # type: ignore[arg-type]


class TestAPIAndExporters(unittest.TestCase):
    def setUp(self) -> None:
        self.repo_root = Path(__file__).resolve().parents[1]
        self.dataset = json.loads(
            (self.repo_root / "examples" / "sample_rfqs.json").read_text(encoding="utf-8")
        )

    def test_sample_dataset_end_to_end_regression(self) -> None:
        engine = FreightRFQEngine()
        results = []
        for case in self.dataset["cases"]:
            res = engine.evaluate_rfq(case["payload"])
            results.append(res)
            self.assertEqual(
                res.routing_decision,
                case["expected_routing"],
                f"Case {case['case_id']} expected {case['expected_routing']}, got {res.routing_decision}",
            )
            if case.get("expect_duplicate"):
                self.assertTrue(res.duplicate_suppressed, f"Case {case['case_id']} expected duplicate_suppressed=True")

        self.assertTrue(engine.audit_trail.verify_chain())
        md_single = export_result_markdown(results[0])
        self.assertIn("Multi-Modal Quote Comparison", md_single)
        self.assertIn("Cost Breakdown", md_single)
        json_single = export_result_json(results[0])
        parsed = json.loads(json_single)
        self.assertEqual(parsed["routing_decision"], "DRAFT_QUOTE_READY")

        batch_md = export_batch_summary_markdown(results)
        self.assertIn("Routing Distribution", batch_md)
        self.assertIn("Duplicates Suppressed", batch_md)

    def test_wsgi_endpoints_health_evaluate_compare_audit(self) -> None:
        engine = FreightRFQEngine()
        app = create_wsgi_app(engine)

        status, _, body = _call_wsgi(app, "GET", "/health")
        self.assertTrue(status.startswith("200"))
        health = json.loads(body.decode("utf-8"))
        self.assertEqual(health["status"], "ok")
        self.assertTrue(health["audit_chain_valid"])

        valid_payload = json.dumps(self.dataset["cases"][0]["payload"]).encode("utf-8")
        status, _, body = _call_wsgi(app, "POST", "/v1/rfq/evaluate", body=valid_payload)
        self.assertTrue(status.startswith("200"))
        eval_json = json.loads(body.decode("utf-8"))
        self.assertEqual(eval_json["routing_decision"], "DRAFT_QUOTE_READY")

        # Markdown response mode
        status, headers, body = _call_wsgi(
            app, "POST", "/v1/rfq/evaluate", body=valid_payload, query="format=markdown"
        )
        self.assertTrue(status.startswith("200"))
        self.assertIn("text/markdown", headers["content-type"])
        self.assertIn("Duplicate RFQ webhook suppressed", body.decode("utf-8"))

        # Compare endpoint does not duplicate-suppress
        status, _, body = _call_wsgi(app, "POST", "/v1/rfq/compare", body=valid_payload)
        self.assertTrue(status.startswith("200"))
        cmp_json = json.loads(body.decode("utf-8"))
        self.assertEqual(cmp_json["quote_comparison"]["lane_key"], "ROTTERDAM-NEW_YORK")

        # Security quarantine returns HTTP 403
        inj_payload = json.dumps(self.dataset["cases"][7]["payload"]).encode("utf-8")
        status, _, _ = _call_wsgi(app, "POST", "/v1/rfq/evaluate", body=inj_payload)
        self.assertTrue(status.startswith("403"))

        # Invalid payload returns HTTP 422
        missing_payload = json.dumps(self.dataset["cases"][8]["payload"]).encode("utf-8")
        status, _, _ = _call_wsgi(app, "POST", "/v1/rfq/evaluate", body=missing_payload)
        self.assertTrue(status.startswith("422"))

        # Audit trail endpoint
        status, _, body = _call_wsgi(app, "GET", "/v1/audit", query="limit=10")
        self.assertTrue(status.startswith("200"))
        audit_json = json.loads(body.decode("utf-8"))
        self.assertTrue(audit_json["chain_valid"])
        self.assertGreaterEqual(audit_json["count"], 4)

    def test_wsgi_error_handling_malformed_oversized_and_404(self) -> None:
        app = create_wsgi_app(FreightRFQEngine())

        status, _, _ = _call_wsgi(app, "POST", "/v1/rfq/evaluate", body=b"{bad json")
        self.assertTrue(status.startswith("400"))

        oversized = b"x" * (300 * 1024)
        status, _, _ = _call_wsgi(app, "POST", "/v1/rfq/evaluate", body=oversized)
        self.assertTrue(status.startswith("413"))

        status, _, _ = _call_wsgi(app, "GET", "/v1/does-not-exist")
        self.assertTrue(status.startswith("404"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
