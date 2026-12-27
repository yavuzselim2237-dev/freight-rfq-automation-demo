"""
Freight RFQ Automation Demo — Deterministic Multi-Modal Pricing, Compliance & Margin Guard Engine.

All freight tariffs, shippers, and sample datasets in this repository are 100% synthetic
for portfolio demonstration purposes. No real carrier or customer integrations are included.
"""
from __future__ import annotations

from freight_rfq.api import create_wsgi_app, run_demo_server
from freight_rfq.config import (
    DEFAULT_LANE_TARIFFS,
    DEFAULT_MODE_TRANSIT_DAYS,
    DRAFT_WATERMARK,
    VALID_INCOTERMS,
    VALID_MODES,
    RFQConfig,
)
from freight_rfq.engine import FreightRFQEngine
from freight_rfq.exporters import (
    export_batch_summary_markdown,
    export_result_json,
    export_result_markdown,
)
from freight_rfq.models import (
    AuditEvent,
    CostBreakdown,
    MissingInfoReport,
    QuoteComparison,
    QuoteOption,
    RFQEvaluationResult,
)
from freight_rfq.storage import (
    AuditTrail,
    IdempotencyStore,
    InMemoryIdempotencyStore,
    JsonFileIdempotencyStore,
    SQLiteIdempotencyStore,
    compute_idempotency_key,
)

__all__ = [
    "AuditEvent",
    "AuditTrail",
    "CostBreakdown",
    "DEFAULT_LANE_TARIFFS",
    "DEFAULT_MODE_TRANSIT_DAYS",
    "DRAFT_WATERMARK",
    "FreightRFQEngine",
    "IdempotencyStore",
    "InMemoryIdempotencyStore",
    "JsonFileIdempotencyStore",
    "MissingInfoReport",
    "QuoteComparison",
    "QuoteOption",
    "RFQConfig",
    "RFQEvaluationResult",
    "SQLiteIdempotencyStore",
    "VALID_INCOTERMS",
    "VALID_MODES",
    "compute_idempotency_key",
    "create_wsgi_app",
    "export_batch_summary_markdown",
    "export_result_json",
    "export_result_markdown",
    "run_demo_server",
]

__version__ = "1.0.0"
