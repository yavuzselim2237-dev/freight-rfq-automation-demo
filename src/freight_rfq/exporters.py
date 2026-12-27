"""Export RFQ evaluation results and batch summaries to deterministic JSON and Markdown."""
from __future__ import annotations

from collections import Counter
import json
from typing import Iterable

from freight_rfq.models import RFQEvaluationResult


def export_result_json(result: RFQEvaluationResult, *, indent: int = 2) -> str:
    """Serialize a single RFQEvaluationResult to formatted JSON."""
    return json.dumps(result.to_dict(), indent=indent, sort_keys=True)


def export_result_markdown(result: RFQEvaluationResult) -> str:
    """Render a broker-friendly Markdown brief for a single RFQEvaluationResult."""
    lines: list[str] = [
        f"# Freight RFQ Evaluation — `{result.idempotency_key}`",
        "",
        f"> **{result.watermark}**",
        "",
        "| Field | Value |",
        "| :--- | :--- |",
        f"| **Routing Decision** | `{result.routing_decision}` |",
        f"| **Valid Payload** | `{result.valid}` |",
        f"| **Duplicate Suppressed** | `{result.duplicate_suppressed}` |",
        f"| **Trade Lane** | `{result.lane_key or 'N/A'}` |",
        f"| **Mode / Incoterms** | `{result.mode or 'N/A'}` / `{result.incoterms or 'N/A'}` |",
        f"| **Chargeable Units** | `{result.chargeable_units or 'N/A'}` |",
        f"| **Carrier Cost Floor** | `${result.carrier_floor_usd} USD` |" if result.carrier_floor_usd else "| **Carrier Cost Floor** | `N/A` |",
        f"| **Recommended Quote** | `${result.recommended_quote_usd} USD` |" if result.recommended_quote_usd else "| **Recommended Quote** | `N/A` |",
        f"| **Gross Margin** | `${result.gross_margin_usd} USD ({result.gross_margin_pct}%)` |" if result.gross_margin_usd else "| **Gross Margin** | `N/A` |",
        f"| **Audit Event ID** | `{result.audit_event_id or 'N/A'}` |",
        "",
    ]

    if result.cost_breakdown is not None:
        cb = result.cost_breakdown
        lines.extend([
            "## Cost Breakdown (USD)",
            "",
            "| Component | Amount (USD) |",
            "| :--- | ---: |",
            f"| Freight Base | ${cb.freight_base_usd} |",
            f"| Fuel Surcharge | ${cb.fuel_surcharge_usd} |",
            f"| Reefer Surcharge | ${cb.reefer_surcharge_usd} |",
            f"| Customs Clearance | ${cb.customs_fee_usd} |",
            f"| Documentation Fee | ${cb.doc_fee_usd} |",
            f"| **Carrier Cost Floor** | **${cb.carrier_floor_usd}** |",
            "",
        ])

    if result.quote_comparison is not None and result.quote_comparison.options:
        qc = result.quote_comparison
        lines.extend([
            f"## Multi-Modal Quote Comparison (`{qc.lane_key}`)",
            "",
            f"- Cheapest Mode: `{qc.cheapest_mode}` | Fastest Mode: `{qc.fastest_mode}`",
            "",
            "| Mode | Chargeable | Est. Transit | Carrier Floor | Target Quote | Gross Margin | Requested |",
            "| :--- | :--- | ---: | ---: | ---: | ---: | :---: |",
        ])
        for opt in qc.options:
            transit = f"{opt.transit_days_est}d" if opt.transit_days_est is not None else "N/A"
            req_mark = "YES" if opt.is_requested_mode else ""
            lines.append(
                f"| `{opt.mode}` | {opt.chargeable_units} | {transit} | "
                f"${opt.cost_breakdown.carrier_floor_usd} | ${opt.recommended_quote_usd} | "
                f"{opt.gross_margin_pct}% | {req_mark} |"
            )
        lines.append("")

    if result.missing_info is not None and (
        result.missing_info.missing_required_fields
        or result.missing_info.missing_recommended_fields
    ):
        lines.append("## Missing Information Diagnostics")
        lines.append("")
        if result.missing_info.missing_required_fields:
            lines.append(
                "- **Missing Required Fields**: "
                + ", ".join(f"`{f}`" for f in result.missing_info.missing_required_fields)
            )
        if result.missing_info.missing_recommended_fields:
            lines.append(
                "- **Missing Recommended Fields**: "
                + ", ".join(f"`{f}`" for f in result.missing_info.missing_recommended_fields)
            )
        lines.append("")

    if result.reasons:
        lines.append("## Routing & Policy Notes")
        lines.append("")
        for reason in result.reasons:
            lines.append(f"- {reason}")
        lines.append("")

    if result.security_flags:
        lines.append("## Security Flags")
        lines.append("")
        for flag in result.security_flags:
            lines.append(f"- `{flag}`")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def export_batch_summary_markdown(results: Iterable[RFQEvaluationResult]) -> str:
    """Render a summary Markdown table for a batch of RFQ evaluation results."""
    items = list(results)
    counts = Counter(r.routing_decision for r in items)
    dup_count = sum(1 for r in items if r.duplicate_suppressed)

    lines: list[str] = [
        "# Freight RFQ Batch Evaluation Summary",
        "",
        f"- **Total Evaluated**: `{len(items)}`",
        f"- **Duplicates Suppressed**: `{dup_count}`",
        "",
        "## Routing Distribution",
        "",
        "| Routing Decision | Count |",
        "| :--- | ---: |",
    ]
    for decision, cnt in sorted(counts.items()):
        lines.append(f"| `{decision}` | {cnt} |")

    lines.extend([
        "",
        "## Individual Results",
        "",
        "| Idempotency Key | Lane | Mode | Floor (USD) | Quote (USD) | Margin % | Routing | Dup |",
        "| :--- | :--- | :--- | ---: | ---: | ---: | :--- | :---: |",
    ])
    for r in items:
        floor = f"${r.carrier_floor_usd}" if r.carrier_floor_usd else "-"
        quote = f"${r.recommended_quote_usd}" if r.recommended_quote_usd else "-"
        margin = f"{r.gross_margin_pct}%" if r.gross_margin_pct else "-"
        lines.append(
            f"| `{r.idempotency_key}` | `{r.lane_key or '-'}` | `{r.mode or '-'}` | "
            f"{floor} | {quote} | {margin} | `{r.routing_decision}` | {'YES' if r.duplicate_suppressed else 'NO'} |"
        )
    return "\n".join(lines).rstrip() + "\n"
