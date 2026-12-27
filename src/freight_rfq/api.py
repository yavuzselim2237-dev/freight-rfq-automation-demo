"""Zero-dependency WSGI application and local stdlib HTTP demo server."""
from __future__ import annotations

import json
from typing import Any, Callable
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

from freight_rfq.engine import FreightRFQEngine
from freight_rfq.exporters import export_result_markdown

MAX_REQUEST_BODY_BYTES = 256 * 1024  # 256 KiB hard limit for fail-closed DoS protection


def _json_response(
    start_response: Callable[..., Any],
    status: str,
    payload: dict[str, Any],
) -> list[bytes]:
    body = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
    headers = [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(body))),
        ("X-Content-Type-Options", "nosniff"),
    ]
    start_response(status, headers)
    return [body]


def _text_response(
    start_response: Callable[..., Any],
    status: str,
    content: str,
    content_type: str = "text/markdown; charset=utf-8",
) -> list[bytes]:
    body = content.encode("utf-8")
    headers = [
        ("Content-Type", content_type),
        ("Content-Length", str(len(body))),
        ("X-Content-Type-Options", "nosniff"),
    ]
    start_response(status, headers)
    return [body]


def _read_json_body(environ: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None, str]:
    raw_len = environ.get("CONTENT_LENGTH", "").strip()
    if raw_len:
        try:
            length = int(raw_len)
        except ValueError:
            return None, "Invalid Content-Length header", "400 Bad Request"
        if length < 0 or length > MAX_REQUEST_BODY_BYTES:
            return None, f"Request body exceeds {MAX_REQUEST_BODY_BYTES} byte limit", "413 Payload Too Large"
        raw_bytes = environ["wsgi.input"].read(length)
    else:
        raw_bytes = environ["wsgi.input"].read(MAX_REQUEST_BODY_BYTES + 1)
        if len(raw_bytes) > MAX_REQUEST_BODY_BYTES:
            return None, f"Request body exceeds {MAX_REQUEST_BODY_BYTES} byte limit", "413 Payload Too Large"

    if not raw_bytes:
        return None, "Request body must not be empty", "400 Bad Request"
    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"Malformed JSON payload: {exc}", "400 Bad Request"
    if not isinstance(parsed, dict):
        return None, "JSON request body must be an object", "400 Bad Request"
    return parsed, None, "200 OK"


def create_wsgi_app(engine: FreightRFQEngine | None = None) -> Callable[[dict[str, Any], Callable[..., Any]], list[bytes]]:
    """
    Create a standard WSGI callable exposing the Freight RFQ Engine over HTTP.

    Endpoints:
      - GET  /health           -> service status & active policy thresholds
      - POST /v1/rfq/evaluate  -> evaluate single RFQ (?format=json|markdown)
      - POST /v1/rfq/compare   -> multi-modal quote comparison for an RFQ payload
      - GET  /v1/audit         -> recent hash-chained audit events (?limit=50)
    """
    svc = engine or FreightRFQEngine()

    def app(environ: dict[str, Any], start_response: Callable[..., Any]) -> list[bytes]:
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "/") or "/"
        qs = parse_qs(environ.get("QUERY_STRING", ""))

        if method == "GET" and path == "/health":
            return _json_response(
                start_response,
                "200 OK",
                {
                    "status": "ok",
                    "service": "freight-rfq-automation-demo",
                    "storage_backend": svc.config.storage_backend,
                    "min_gross_margin_pct": str(svc.config.min_gross_margin_pct),
                    "default_target_margin_pct": str(svc.config.default_target_margin_pct),
                    "idempotency_records": svc.idempotency_count,
                    "audit_chain_valid": svc.audit_trail.verify_chain(),
                },
            )

        if method == "POST" and path == "/v1/rfq/evaluate":
            body, err, err_status = _read_json_body(environ)
            if err is not None or body is None:
                return _json_response(start_response, err_status, {"error": err})

            include_cmp = qs.get("compare", ["true"])[0].lower() != "false"
            result = svc.evaluate_rfq(body, include_comparison=include_cmp)

            status = "200 OK"
            if result.routing_decision == "SECURITY_QUARANTINE":
                status = "403 Forbidden"
            elif result.routing_decision == "REJECTED_INVALID":
                status = "422 Unprocessable Entity"

            fmt = qs.get("format", ["json"])[0].lower()
            if fmt == "markdown":
                return _text_response(start_response, status, export_result_markdown(result))
            return _json_response(start_response, status, result.to_dict())

        if method == "POST" and path == "/v1/rfq/compare":
            body, err, err_status = _read_json_body(environ)
            if err is not None or body is None:
                return _json_response(start_response, err_status, {"error": err})

            # Evaluate without polluting idempotency store by delegating to a fresh ephemeral engine
            ephemeral = FreightRFQEngine(config=svc.config)
            result = ephemeral.evaluate_rfq(body, include_comparison=True)
            if result.routing_decision == "SECURITY_QUARANTINE":
                return _json_response(start_response, "403 Forbidden", result.to_dict())
            if not result.valid:
                return _json_response(start_response, "422 Unprocessable Entity", result.to_dict())
            return _json_response(
                start_response,
                "200 OK",
                {
                    "lane_key": result.lane_key,
                    "requested_mode": result.mode,
                    "routing_decision": result.routing_decision,
                    "quote_comparison": result.quote_comparison.to_dict() if result.quote_comparison else None,
                },
            )

        if method == "GET" and path == "/v1/audit":
            raw_limit = qs.get("limit", ["50"])[0]
            try:
                limit = max(1, min(500, int(raw_limit)))
            except ValueError:
                return _json_response(start_response, "400 Bad Request", {"error": "Invalid limit parameter"})
            events = [e.to_dict() for e in svc.audit_trail.events(limit=limit)]
            return _json_response(
                start_response,
                "200 OK",
                {
                    "count": len(events),
                    "chain_valid": svc.audit_trail.verify_chain(),
                    "events": events,
                },
            )

        return _json_response(start_response, "404 Not Found", {"error": f"Route {method} {path} not found"})

    return app


def run_demo_server(host: str = "127.0.0.1", port: int = 8080, engine: FreightRFQEngine | None = None) -> None:
    """Run the zero-dependency local WSGI demo server."""
    app = create_wsgi_app(engine=engine)
    with make_server(host, port, app) as httpd:
        print(f"Freight RFQ Automation Demo listening on http://{host}:{port}")
        httpd.serve_forever()
