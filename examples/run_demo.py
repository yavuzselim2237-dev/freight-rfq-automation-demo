"""End-to-end demonstration script evaluating the synthetic RFQ dataset."""
from __future__ import annotations

import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from freight_rfq import (
    FreightRFQEngine,
    export_batch_summary_markdown,
    export_result_markdown,
)


def main() -> None:
    dataset_path = REPO_ROOT / "examples" / "sample_rfqs.json"
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))

    with FreightRFQEngine() as engine:
        payloads = [case["payload"] for case in dataset["cases"]]
        results = engine.evaluate_batch(payloads)

        print(export_batch_summary_markdown(results))
        print("=" * 72)
        print(export_result_markdown(results[0]))
        print(f"Audit chain valid: {engine.audit_trail.verify_chain()} ({len(engine.audit_trail.events())} events)")


if __name__ == "__main__":
    main()
