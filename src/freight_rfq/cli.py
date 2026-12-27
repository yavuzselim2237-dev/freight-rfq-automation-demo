"""Command-line interface for evaluating synthetic RFQs or running the local WSGI demo server."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from freight_rfq.api import run_demo_server
from freight_rfq.config import RFQConfig
from freight_rfq.engine import FreightRFQEngine
from freight_rfq.exporters import (
    export_batch_summary_markdown,
    export_result_json,
    export_result_markdown,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="freight-rfq",
        description="Deterministic Multi-Modal Freight RFQ Evaluation & Margin Guard CLI (Synthetic Demo)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    eval_cmd = sub.add_parser("evaluate", help="Evaluate a single RFQ JSON file or a dataset batch")
    eval_cmd.add_argument("input_path", type=Path, help="Path to RFQ JSON file (object or {'cases': [...]})")
    eval_cmd.add_argument("--format", choices=["json", "markdown"], default="markdown", help="Output format")
    eval_cmd.add_argument("--state-path", type=Path, default=None, help="Optional JSON or SQLite idempotency store path")
    eval_cmd.add_argument("--audit-log", type=Path, default=None, help="Optional append-only JSONL audit log path")

    serve_cmd = sub.add_parser("serve", help="Run the zero-dependency local WSGI demo server")
    serve_cmd.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    serve_cmd.add_argument("--port", type=int, default=8080, help="Bind port (default: 8080)")
    serve_cmd.add_argument("--state-path", type=Path, default=None, help="Optional JSON or SQLite idempotency store path")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = RFQConfig.from_env()

    if args.command == "serve":
        with FreightRFQEngine(config=config, state_path=args.state_path) as engine:
            run_demo_server(host=args.host, port=args.port, engine=engine)
        return 0

    if args.command == "evaluate":
        raw = json.loads(args.input_path.read_text(encoding="utf-8"))
        if args.audit_log is not None:
            config = RFQConfig(
                min_gross_margin_pct=config.min_gross_margin_pct,
                default_target_margin_pct=config.default_target_margin_pct,
                audit_log_path=args.audit_log,
            )
        with FreightRFQEngine(config=config, state_path=args.state_path) as engine:
            if isinstance(raw, dict) and isinstance(raw.get("cases"), list):
                payloads = [c["payload"] if isinstance(c, dict) and "payload" in c else c for c in raw["cases"]]
                results = engine.evaluate_batch(payloads)
                if args.format == "json":
                    print(json.dumps([r.to_dict() for r in results], indent=2, sort_keys=True))
                else:
                    print(export_batch_summary_markdown(results))
            elif isinstance(raw, list):
                results = engine.evaluate_batch(raw)
                if args.format == "json":
                    print(json.dumps([r.to_dict() for r in results], indent=2, sort_keys=True))
                else:
                    print(export_batch_summary_markdown(results))
            else:
                res = engine.evaluate_rfq(raw)
                if args.format == "json":
                    print(export_result_json(res))
                else:
                    print(export_result_markdown(res))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
