"""Typed data models for structured RFQ evaluation, quote comparison, and audit records."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from freight_rfq.config import DRAFT_WATERMARK


@dataclass
class CostBreakdown:
    """Deterministic USD cost components summing to carrier_floor_usd."""

    freight_base_usd: str
    fuel_surcharge_usd: str
    reefer_surcharge_usd: str
    customs_fee_usd: str
    doc_fee_usd: str
    carrier_floor_usd: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MissingInfoReport:
    """Structured missing-information diagnostics for intake triage."""

    is_complete: bool
    missing_required_fields: list[str] = field(default_factory=list)
    missing_recommended_fields: list[str] = field(default_factory=list)
    validation_errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class QuoteOption:
    """A single modal pricing option computed on the same trade lane."""

    mode: str
    lane_key: str
    chargeable_units: str
    transit_days_est: int | None
    cost_breakdown: CostBreakdown
    recommended_quote_usd: str
    gross_margin_usd: str
    gross_margin_pct: str
    is_requested_mode: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class QuoteComparison:
    """Side-by-side comparison of available modes on a trade lane."""

    lane_key: str
    requested_mode: str
    cheapest_mode: str | None
    fastest_mode: str | None
    options: list[QuoteOption] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AuditEvent:
    """Tamper-evident structured audit event with SHA-256 hash chaining."""

    event_id: str
    timestamp_utc: str
    idempotency_key: str
    routing_decision: str
    duplicate_suppressed: bool
    lane_key: str | None
    mode: str | None
    carrier_floor_usd: str | None
    recommended_quote_usd: str | None
    gross_margin_pct: str | None
    reasons: list[str]
    security_flags: list[str]
    prev_hash: str
    event_hash: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RFQEvaluationResult:
    """Canonical output of evaluating an incoming freight RFQ payload."""

    idempotency_key: str
    duplicate_suppressed: bool
    valid: bool
    routing_decision: str  # DRAFT_QUOTE_READY | MARGIN_ESCALATION_HOLD | COMPLIANCE_HUMAN_REVIEW | SECURITY_QUARANTINE | REJECTED_INVALID
    lane_key: str | None = None
    mode: str | None = None
    incoterms: str | None = None
    chargeable_units: str | None = None
    cost_breakdown: CostBreakdown | None = None
    carrier_floor_usd: str | None = None
    recommended_quote_usd: str | None = None
    gross_margin_usd: str | None = None
    gross_margin_pct: str | None = None
    missing_info: MissingInfoReport | None = None
    quote_comparison: QuoteComparison | None = None
    reasons: list[str] = field(default_factory=list)
    security_flags: list[str] = field(default_factory=list)
    draft_only: bool = True
    requires_approval: bool = True
    watermark: str = DRAFT_WATERMARK
    draft_quote_text: str | None = None
    audit_event_id: str | None = None
    processed_at_utc: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RFQEvaluationResult:
        raw = dict(data)
        if isinstance(raw.get("cost_breakdown"), dict):
            raw["cost_breakdown"] = CostBreakdown(**raw["cost_breakdown"])
        if isinstance(raw.get("missing_info"), dict):
            raw["missing_info"] = MissingInfoReport(**raw["missing_info"])
        if isinstance(raw.get("quote_comparison"), dict):
            qc_raw = dict(raw["quote_comparison"])
            opts: list[QuoteOption] = []
            for item in qc_raw.get("options", []):
                if isinstance(item, dict):
                    opt_dict = dict(item)
                    if isinstance(opt_dict.get("cost_breakdown"), dict):
                        opt_dict["cost_breakdown"] = CostBreakdown(**opt_dict["cost_breakdown"])
                    opts.append(QuoteOption(**opt_dict))
                else:
                    opts.append(item)
            qc_raw["options"] = opts
            raw["quote_comparison"] = QuoteComparison(**qc_raw)
        return cls(**raw)
