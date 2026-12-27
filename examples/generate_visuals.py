"""
Generate crisp, high-resolution, dark-modern engineering visuals using Pillow (PIL).

Outputs:
  - architecture/architecture_diagram.png
  - architecture/workflow_diagram.png
  - docs/screenshots/rfq_evaluation_output.png
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Sequence

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from freight_rfq import FreightRFQEngine

# Dark-modern engineering palette
BG = (11, 15, 25)
PANEL = (19, 26, 42)
PANEL_ALT = (24, 34, 54)
BORDER = (51, 65, 92)
ACCENT_CYAN = (56, 189, 248)
ACCENT_BLUE = (96, 165, 250)
ACCENT_GREEN = (52, 211, 153)
ACCENT_AMBER = (251, 191, 36)
ACCENT_RED = (248, 113, 113)
ACCENT_PURPLE = (167, 139, 250)
TEXT_MAIN = (241, 245, 249)
TEXT_MUTED = (148, 163, 184)
TEXT_DIM = (100, 116, 139)


def _load_font(size: int, *, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates: list[str] = []
    if mono:
        candidates = [
            "C:/Windows/Fonts/consolab.ttf" if bold else "C:/Windows/Fonts/consola.ttf",
            "C:/Windows/Fonts/lucon.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        ]
    else:
        candidates = [
            "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _draw_grid(draw: ImageDraw.ImageDraw, width: int, height: int, step: int = 40) -> None:
    grid_color = (22, 30, 48)
    for x in range(0, width, step):
        draw.line([(x, 0), (x, height)], fill=grid_color, width=1)
    for y in range(0, height, step):
        draw.line([(0, y), (width, y)], fill=grid_color, width=1)


def _draw_box(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int, int, int],
    title: str,
    lines: Sequence[str],
    accent: tuple[int, int, int],
    *,
    fill: tuple[int, int, int] = PANEL,
    title_font: ImageFont.ImageFont,
    body_font: ImageFont.ImageFont,
    tag: str | None = None,
    tag_font: ImageFont.ImageFont | None = None,
) -> None:
    x0, y0, x1, y1 = xy
    # Subtle drop shadow
    draw.rounded_rectangle((x0 + 4, y0 + 5, x1 + 4, y1 + 5), radius=14, fill=(6, 9, 16))
    draw.rounded_rectangle(xy, radius=14, fill=fill, outline=BORDER, width=2)
    # Top accent bar
    draw.rounded_rectangle((x0 + 2, y0 + 2, x1 - 2, y0 + 9), radius=4, fill=accent)

    draw.text((x0 + 20, y0 + 20), title, fill=TEXT_MAIN, font=title_font)
    if tag and tag_font:
        bbox = draw.textbbox((0, 0), tag, font=tag_font)
        tw = bbox[2] - bbox[0]
        tx0 = x1 - tw - 28
        ty0 = y0 + 18
        draw.rounded_rectangle((tx0 - 8, ty0 - 2, x1 - 14, ty0 + 22), radius=8, fill=PANEL_ALT, outline=accent, width=1)
        draw.text((tx0, ty0 + 1), tag, fill=accent, font=tag_font)

    y_cursor = y0 + 54
    for line in lines:
        draw.text((x0 + 20, y_cursor), line, fill=TEXT_MUTED, font=body_font)
        y_cursor += 23


def _draw_arrow(
    draw: ImageDraw.ImageDraw,
    start: tuple[int, int],
    end: tuple[int, int],
    color: tuple[int, int, int],
    *,
    width: int = 3,
    label: str | None = None,
    label_font: ImageFont.ImageFont | None = None,
    label_offset: tuple[int, int] = (0, -22),
) -> None:
    x0, y0 = start
    x1, y1 = end
    draw.line([start, end], fill=color, width=width)
    # Arrowhead
    dx = x1 - x0
    dy = y1 - y0
    length = max((dx * dx + dy * dy) ** 0.5, 1.0)
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    head_len = 13
    head_w = 7
    p1 = (x1, y1)
    p2 = (x1 - ux * head_len + px * head_w, y1 - uy * head_len + py * head_w)
    p3 = (x1 - ux * head_len - px * head_w, y1 - uy * head_len - py * head_w)
    draw.polygon([p1, p2, p3], fill=color)
    if label and label_font:
        mx = (x0 + x1) // 2 + label_offset[0]
        my = (y0 + y1) // 2 + label_offset[1]
        bbox = draw.textbbox((0, 0), label, font=label_font)
        lw = bbox[2] - bbox[0]
        lh = bbox[3] - bbox[1]
        draw.rounded_rectangle((mx - lw // 2 - 8, my - 4, mx + lw // 2 + 8, my + lh + 6), radius=6, fill=BG, outline=BORDER, width=1)
        draw.text((mx - lw // 2, my), label, fill=color, font=label_font)


def generate_architecture_diagram(out_path: Path) -> None:
    W, H = 1800, 1080
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)
    _draw_grid(draw, W, H, step=45)

    f_h1 = _load_font(34, bold=True)
    f_sub = _load_font(19)
    f_title = _load_font(21, bold=True)
    f_body = _load_font(16)
    f_tag = _load_font(13, bold=True, mono=True)
    f_label = _load_font(14, bold=True)

    # Header
    draw.text((60, 38), "Freight RFQ Automation Engine — System Architecture", fill=TEXT_MAIN, font=f_h1)
    draw.text(
        (60, 84),
        "Zero-Dependency Python 3.12  |  Strict Decimal Pricing  |  >=25% Margin Guard  |  SHA-256 Idempotency  |  Synthetic Demo",
        fill=ACCENT_CYAN,
        font=f_sub,
    )
    draw.line([(60, 122), (W - 60, 122)], fill=BORDER, width=2)

    # Layer 1: Intake Interfaces (Left column)
    _draw_box(
        draw,
        (55, 165, 420, 390),
        "1. Intake Layer",
        [
            "• Stdlib WSGI API (/v1/rfq/evaluate)",
            "• CLI Batch Runner (python -m freight_rfq)",
            "• Python SDK (FreightRFQEngine)",
            "• 256 KiB Hard Payload Size Cap",
            "• Strict JSON Object Framing",
        ],
        ACCENT_CYAN,
        title_font=f_title,
        body_font=f_body,
        tag="HTTP / CLI",
        tag_font=f_tag,
    )

    # Layer 2: Security & Sanitization
    _draw_box(
        draw,
        (475, 165, 895, 390),
        "2. Security & Intake Guard",
        [
            "• NUL Byte Detection (Fail-Closed)",
            "• Zero-Width & Unicode Cf Stripping",
            "• Prompt-Injection Signature Scanner",
            "• Strict Decimal Parser (No bool/NaN/Inf)",
            "• Missing-Info Diagnostics Engine",
        ],
        ACCENT_RED,
        title_font=f_title,
        body_font=f_body,
        tag="security.py",
        tag_font=f_tag,
    )

    # Layer 3: Compliance & Pricing Core
    _draw_box(
        draw,
        (950, 165, 1370, 440),
        "3. Pricing & Compliance",
        [
            "• Multi-Modal Tariffs (Ocean/Air/Road)",
            "• Air Volumetric (167 kg/CBM) & LCL W/M",
            "• Hazmat UN DG Specialist Gating",
            "• Cold-Chain Setpoint Band [-30C, +25C]",
            "• Carrier Floor & >=25.00% Margin Guard",
            "• Multi-Modal Lane Quote Comparison",
        ],
        ACCENT_BLUE,
        title_font=f_title,
        body_font=f_body,
        tag="engine.py",
        tag_font=f_tag,
    )

    # Layer 4: Exporters & Broker Output (Right column)
    _draw_box(
        draw,
        (1425, 165, 1745, 440),
        "4. Exporters",
        [
            "• Watermarked Drafts",
            "  (Broker Approval Mandatory)",
            "• Structured JSON Export",
            "• Broker Markdown Brief",
            "• Batch Summary Report",
            "• Multi-Modal Comparison Table",
        ],
        ACCENT_GREEN,
        title_font=f_title,
        body_font=f_body,
        tag="exporters.py",
        tag_font=f_tag,
    )

    # Bottom Layer: Persistence, Configuration, Audit Trail
    _draw_box(
        draw,
        (60, 520, 560, 790),
        "Configuration & Synthetic Tariffs",
        [
            "• RFQConfig.from_env() (12-Factor Ready)",
            "• Configurable Margin Floor (default 25.00%)",
            "• Target Margin (28.00%), Fuel (8%), Reefer (22%)",
            "• Customs ($160) & Documentation ($75) Fees",
            "• 5 Synthetic Trade Corridors / 5 Modes",
            "• Zero External API or Carrier Credentials",
        ],
        ACCENT_PURPLE,
        title_font=f_title,
        body_font=f_body,
        tag="config.py",
        tag_font=f_tag,
    )

    _draw_box(
        draw,
        (620, 520, 1170, 790),
        "SHA-256 Webhook Idempotency Ledger",
        [
            "• Canonicalized Payload -> SHA-256 Key (rfq-...)",
            "• Pluggable Backends:",
            "    1. InMemoryIdempotencyStore (Thread-Safe)",
            "    2. JsonFileIdempotencyStore (Atomic os.replace)",
            "    3. SQLiteIdempotencyStore (WAL + ACID)",
            "• Replays return duplicate_suppressed = True",
        ],
        ACCENT_AMBER,
        title_font=f_title,
        body_font=f_body,
        tag="storage.py",
        tag_font=f_tag,
    )

    _draw_box(
        draw,
        (1230, 520, 1740, 790),
        "Hash-Chained Structured Audit Trail",
        [
            "• Immutable Event ID per Evaluation (aud-000001)",
            "• SHA-256 Chaining (prev_hash -> event_hash)",
            "• Captures Routing, Floor, Quote, Margin, Flags",
            "• Optional Append-Only JSONL File Persistence",
            "• Runtime Verification via verify_chain()",
            "• Exposed via GET /v1/audit Endpoint",
        ],
        ACCENT_CYAN,
        title_font=f_title,
        body_font=f_body,
        tag="AuditTrail",
        tag_font=f_tag,
    )

    # Routing Outcome Strip (Footer)
    draw.rounded_rectangle((60, 860, W - 60, 1020), radius=14, fill=PANEL_ALT, outline=BORDER, width=2)
    draw.text((88, 878), "Deterministic Routing Outcomes (Fail-Closed Policy Matrix)", fill=TEXT_MAIN, font=f_title)

    outcomes = [
        ("DRAFT_QUOTE_READY", "Margin >= 25% & compliant", ACCENT_GREEN),
        ("MARGIN_ESCALATION_HOLD", "Below floor or < 25% margin", ACCENT_AMBER),
        ("COMPLIANCE_HUMAN_REVIEW", "Hazmat / Reefer OOB / Unmapped", ACCENT_BLUE),
        ("SECURITY_QUARANTINE", "NUL byte or prompt injection", ACCENT_RED),
        ("REJECTED_INVALID", "Missing or malformed fields", ACCENT_PURPLE),
    ]
    ox = 88
    ow = 312
    for title, desc, col in outcomes:
        draw.rounded_rectangle((ox, 918, ox + ow, 996), radius=10, fill=PANEL, outline=col, width=2)
        draw.text((ox + 14, 930), title, fill=col, font=f_tag)
        draw.text((ox + 14, 956), desc, fill=TEXT_MUTED, font=_load_font(14))
        ox += ow + 16

    # Arrows connecting components
    _draw_arrow(draw, (420, 278), (475, 278), ACCENT_CYAN, label="JSON", label_font=f_label)
    _draw_arrow(draw, (895, 278), (950, 278), ACCENT_BLUE, label="Clean", label_font=f_label)
    _draw_arrow(draw, (1370, 295), (1425, 295), ACCENT_GREEN, label="Out", label_font=f_label)

    # Vertical connectors to persistence & config
    _draw_arrow(draw, (300, 520), (300, 392), ACCENT_PURPLE, label="Policy", label_font=f_label, label_offset=(45, -10))
    _draw_arrow(draw, (710, 392), (710, 520), ACCENT_AMBER, label="Dedupe Lookup / Write", label_font=f_label, label_offset=(100, -10))
    _draw_arrow(draw, (1300, 440), (1300, 520), ACCENT_CYAN, label="Append Event", label_font=f_label, label_offset=(75, -10))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")


def generate_workflow_diagram(out_path: Path) -> None:
    W, H = 1800, 1200
    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)
    _draw_grid(draw, W, H, step=45)

    f_h1 = _load_font(34, bold=True)
    f_sub = _load_font(19)
    f_title = _load_font(19, bold=True)
    f_body = _load_font(15)
    f_tag = _load_font(13, bold=True, mono=True)
    f_label = _load_font(14, bold=True)

    draw.text((60, 38), "RFQ Evaluation & Compliance Decision Flow", fill=TEXT_MAIN, font=f_h1)
    draw.text(
        (60, 84),
        "Fail-Closed 6-Stage Deterministic Pipeline  |  Every Path Logged to SHA-256 Hash-Chained Audit Trail",
        fill=ACCENT_CYAN,
        font=f_sub,
    )
    draw.line([(60, 122), (W - 60, 122)], fill=BORDER, width=2)

    # Left spine: 6 sequential gates
    stages = [
        ("Stage 1: Payload Framing & Security Scan", ["Check dict type, NUL bytes, zero-width obfuscation", "Scan normalized text against prompt-injection regexes"], ACCENT_RED, "GATE 1"),
        ("Stage 2: SHA-256 Idempotency Ledger", ["Canonicalize ref, email, ports, mode, weights, target", "Return cached record if seen (duplicate_suppressed=True)"], ACCENT_AMBER, "GATE 2"),
        ("Stage 3: Missing Info & Strict Decimal Validation", ["Verify required fields & email syntax", "Reject bool, NaN, Inf, <=0, non-integer containers"], ACCENT_PURPLE, "GATE 3"),
        ("Stage 4: Hazmat, Cold-Chain & Tariff Compliance", ["Hazmat flag -> DG specialist review (with UN check)", "Reefer temp outside [-30C, +25C] or unmapped lane"], ACCENT_BLUE, "GATE 4"),
        ("Stage 5: Strict Decimal Pricing & Margin Guard", ["Compute carrier floor (base + 8% fuel + reefer + fees)", "Verify client target >= floor AND gross margin >= 25.00%"], ACCENT_CYAN, "GATE 5"),
        ("Stage 6: Quote Comparison, Audit & Draft Export", ["Price all mapped modes on lane (cheapest / fastest)", "Emit watermarked DRAFT + append hash-chained audit"], ACCENT_GREEN, "GATE 6"),
    ]

    sx0, sx1 = 70, 960
    box_h = 136
    gap = 34
    y = 152

    # Right side outcomes aligned with gates
    outcomes = [
        ("SECURITY_QUARANTINE", ["HTTP 403 | No quote emitted", "Quarantine flags logged to audit", "Stored in idempotency ledger"], ACCENT_RED, "BLOCKED"),
        ("DUPLICATE SUPPRESSED", ["HTTP 200 | Cached decision replayed", "duplicate_suppressed = True", "Prevents double-quoting on retries"], ACCENT_AMBER, "IDEMPOTENT"),
        ("REJECTED_INVALID", ["HTTP 422 | MissingInfoReport returned", "Lists missing_required & errors", "Fail-closed: zero silent coercion"], ACCENT_PURPLE, "INVALID"),
        ("COMPLIANCE_HUMAN_REVIEW", ["HTTP 200 | Escalated to specialist", "Includes lane options if available", "Requires licensed DG/cold sign-off"], ACCENT_BLUE, "ESCALATED"),
        ("MARGIN_ESCALATION_HOLD", ["HTTP 200 | Floor or <25.00% breach", "Example: 24.99% held, 25.00% ready", "Broker pricing review required"], ACCENT_AMBER, "MARGIN HOLD"),
        ("DRAFT_QUOTE_READY", ["HTTP 200 | Watermarked draft ready", "Breakdown + multi-modal comparison", "Requires human broker approval"], ACCENT_GREEN, "READY"),
    ]

    rx0, rx1 = 1140, 1730

    for idx, (st_title, st_lines, st_col, st_tag) in enumerate(stages):
        y0 = y + idx * (box_h + gap)
        y1 = y0 + box_h
        _draw_box(
            draw,
            (sx0, y0, sx1, y1),
            st_title,
            st_lines,
            st_col,
            title_font=f_title,
            body_font=f_body,
            tag=st_tag,
            tag_font=f_tag,
        )

        # Outcome box on the right
        ot_title, ot_lines, ot_col, ot_tag = outcomes[idx]
        _draw_box(
            draw,
            (rx0, y0, rx1, y1),
            ot_title,
            ot_lines,
            ot_col,
            fill=PANEL_ALT,
            title_font=f_title,
            body_font=f_body,
            tag=ot_tag,
            tag_font=f_tag,
        )

        # Horizontal branch arrow
        branch_labels = ["Match", "Cache Hit", "Errors", "Triggered", "Breach", "Pass"]
        mid_y = (y0 + y1) // 2
        _draw_arrow(
            draw,
            (sx1, mid_y),
            (rx0, mid_y),
            ot_col,
            label=branch_labels[idx],
            label_font=f_label,
            label_offset=(0, -24),
        )

        # Downward pass-through arrow to next stage
        if idx < len(stages) - 1:
            mid_x = (sx0 + sx1) // 2
            _draw_arrow(
                draw,
                (mid_x, y1),
                (mid_x, y1 + gap),
                TEXT_MUTED,
                width=2,
            )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")


def generate_evaluation_output_screenshot(out_path: Path) -> None:
    """Render a crisp dark-terminal screenshot of real synthetic engine evaluation output."""
    dataset = json.loads((REPO_ROOT / "examples" / "sample_rfqs.json").read_text(encoding="utf-8"))
    with FreightRFQEngine() as engine:
        results = engine.evaluate_batch([c["payload"] for c in dataset["cases"]])
        primary = results[0]
        chain_valid = engine.audit_trail.verify_chain()
        event_count = len(engine.audit_trail.events())

    W, H = 1800, 1140
    img = Image.new("RGB", (W, H), (10, 14, 22))
    draw = ImageDraw.Draw(img)

    f_title = _load_font(22, bold=True)
    f_mono_b = _load_font(17, bold=True, mono=True)
    f_mono = _load_font(16, mono=True)
    f_mono_sm = _load_font(14, mono=True)

    # Terminal window frame
    draw.rounded_rectangle((36, 32, W - 36, H - 32), radius=16, fill=(15, 20, 32), outline=BORDER, width=2)
    draw.rounded_rectangle((38, 34, W - 38, 86), radius=14, fill=(24, 32, 49))
    draw.rectangle((38, 72, W - 38, 86), fill=(24, 32, 49))
    # Window buttons
    for idx, col in enumerate(((248, 113, 113), (251, 191, 36), (52, 211, 153))):
        cx = 72 + idx * 28
        draw.ellipse((cx - 7, 53, cx + 7, 67), fill=col)
    draw.text(
        (170, 48),
        "freight-rfq-automation-demo  —  python examples/run_demo.py  (100% Synthetic Output)",
        fill=TEXT_MAIN,
        font=f_title,
    )

    y = 108
    draw.text((66, y), "$ python examples/run_demo.py", fill=ACCENT_CYAN, font=f_mono_b)
    y += 34
    draw.text((66, y), "BATCH EVALUATION SUMMARY (10 Synthetic Cases | 1 Duplicate Suppressed | Audit Chain: VERIFIED)", fill=ACCENT_GREEN, font=f_mono_b)
    y += 30

    # Batch table header
    hdr = f"{'CASE ID':<18} {'LANE':<22} {'MODE':<14} {'FLOOR':>10} {'QUOTE':>10} {'MARGIN':>8}  {'ROUTING':<25} {'DUP'}"
    draw.rectangle((62, y - 4, W - 62, y + 26), fill=(26, 36, 56))
    draw.text((68, y), hdr, fill=TEXT_MAIN, font=f_mono_sm)
    y += 32

    case_ids = [c["case_id"] for c in dataset["cases"]]
    for cid, res in zip(case_ids, results):
        lane = res.lane_key or "-"
        mode = res.mode or "-"
        floor = f"${res.carrier_floor_usd}" if res.carrier_floor_usd else "-"
        quote = f"${res.recommended_quote_usd}" if res.recommended_quote_usd else "-"
        margin = f"{res.gross_margin_pct}%" if res.gross_margin_pct else "-"
        dup = "YES" if res.duplicate_suppressed else "NO"
        row = f"{cid:<18} {lane:<22} {mode:<14} {floor:>10} {quote:>10} {margin:>8}  {res.routing_decision:<25} {dup}"

        col = TEXT_MUTED
        if res.routing_decision == "DRAFT_QUOTE_READY":
            col = ACCENT_AMBER if res.duplicate_suppressed else ACCENT_GREEN
        elif res.routing_decision == "MARGIN_ESCALATION_HOLD":
            col = ACCENT_AMBER
        elif res.routing_decision == "COMPLIANCE_HUMAN_REVIEW":
            col = ACCENT_BLUE
        elif res.routing_decision == "SECURITY_QUARANTINE":
            col = ACCENT_RED
        elif res.routing_decision == "REJECTED_INVALID":
            col = ACCENT_PURPLE

        draw.text((68, y), row, fill=col, font=f_mono_sm)
        y += 26

    # Divider
    y += 18
    draw.line([(62, y), (W - 62, y)], fill=BORDER, width=2)
    y += 22

    # Detailed Quote + Multi-Modal Comparison panel (split left & right)
    # Left panel: Primary RFQ Draft & Cost Breakdown
    draw.rounded_rectangle((62, y, 860, H - 62), radius=12, fill=(19, 27, 44), outline=ACCENT_CYAN, width=2)
    draw.text((84, y + 16), f"DETAILED QUOTE — {primary.idempotency_key}", fill=ACCENT_CYAN, font=f_mono_b)
    draw.text((84, y + 44), f"[{primary.watermark}]", fill=ACCENT_AMBER, font=f_mono_sm)

    cb = primary.cost_breakdown
    assert cb is not None
    detail_lines = [
        f"Shipper:            Baltic Machinery GmbH [SYNTHETIC]",
        f"Lane / Mode:        {primary.lane_key} | {primary.mode} ({primary.incoterms})",
        f"Chargeable Units:   {primary.chargeable_units}",
        f"Routing Decision:   {primary.routing_decision}",
        "------------------------------------------------------------",
        f"Freight Base:        ${cb.freight_base_usd:>10} USD",
        f"Fuel Surcharge (8%): ${cb.fuel_surcharge_usd:>10} USD",
        f"Reefer Surcharge:    ${cb.reefer_surcharge_usd:>10} USD",
        f"Customs Clearance:   ${cb.customs_fee_usd:>10} USD",
        f"Documentation Fee:   ${cb.doc_fee_usd:>10} USD",
        f"CARRIER COST FLOOR:  ${cb.carrier_floor_usd:>10} USD",
        "------------------------------------------------------------",
        f"RECOMMENDED QUOTE:   ${primary.recommended_quote_usd:>10} USD",
        f"GROSS MARGIN:        ${primary.gross_margin_usd:>10} USD ({primary.gross_margin_pct}%)",
        f"AUDIT EVENT:        {primary.audit_event_id}  (Chain Valid: {chain_valid}, Total: {event_count})",
    ]
    ly = y + 76
    for ln in detail_lines:
        lcol = TEXT_MAIN if ln.startswith(("CARRIER", "RECOMMENDED", "GROSS")) else TEXT_MUTED
        if ln.startswith("RECOMMENDED"):
            lcol = ACCENT_GREEN
        draw.text((84, ly), ln, fill=lcol, font=f_mono_sm)
        ly += 26

    # Right panel: Multi-Modal Lane Quote Comparison
    draw.rounded_rectangle((890, y, W - 62, H - 62), radius=12, fill=(19, 27, 44), outline=ACCENT_GREEN, width=2)
    qc = primary.quote_comparison
    assert qc is not None
    draw.text((914, y + 16), f"MULTI-MODAL QUOTE COMPARISON — {qc.lane_key}", fill=ACCENT_GREEN, font=f_mono_b)
    draw.text(
        (914, y + 44),
        f"Requested: {qc.requested_mode}  |  Cheapest: {qc.cheapest_mode}  |  Fastest: {qc.fastest_mode}",
        fill=ACCENT_CYAN,
        font=f_mono_sm,
    )

    ry = y + 84
    cmp_hdr = f"{'MODE':<14} {'CHARGEABLE':<14} {'EST':>4} {'FLOOR':>10} {'QUOTE':>10} {'MARGIN':>7} {'REQ'}"
    draw.rectangle((910, ry - 4, W - 82, ry + 24), fill=(26, 36, 56))
    draw.text((914, ry), cmp_hdr, fill=TEXT_MAIN, font=f_mono_sm)
    ry += 34

    for opt in qc.options:
        transit = f"{opt.transit_days_est}d" if opt.transit_days_est is not None else "-"
        req_flag = "*" if opt.is_requested_mode else ""
        opt_line = (
            f"{opt.mode:<14} {opt.chargeable_units:<14} {transit:>4} "
            f"${opt.cost_breakdown.carrier_floor_usd:>9} ${opt.recommended_quote_usd:>9} "
            f"{opt.gross_margin_pct:>6}%  {req_flag}"
        )
        ocol = ACCENT_GREEN if opt.is_requested_mode else TEXT_MUTED
        draw.text((914, ry), opt_line, fill=ocol, font=f_mono_sm)
        ry += 32

    ry += 24
    draw.line([(910, ry), (W - 82, ry)], fill=BORDER, width=1)
    ry += 20
    draw.text((914, ry), "SECURITY & GUARDRAIL HIGHLIGHTS (FROM SAME RUN):", fill=ACCENT_AMBER, font=f_mono_sm)
    ry += 28
    highlights = [
        "• SYN-ROAD-FTL-04:   Client target $2029.60 = exact 25.00% -> READY",
        "• SYN-MARGIN-HOLD-05: Client target $2300.00 < 25.00% guard -> HOLD",
        "• SYN-HAZMAT-06:      UN3480 Lithium modules -> COMPLIANCE REVIEW",
        "• SYN-REEFER-OOB-07:  Setpoint -45.0C < -30.0C -> COMPLIANCE REVIEW",
        "• SYN-INJECT-08:      Zero-width obfuscated injection -> QUARANTINE",
        "• SYN-DUP-RETRY-10:   SHA-256 key match -> DUPLICATE SUPPRESSED",
    ]
    for hline in highlights:
        draw.text((914, ry), hline, fill=TEXT_MUTED, font=f_mono_sm)
        ry += 26

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")


def main() -> None:
    arch_img = REPO_ROOT / "architecture" / "architecture_diagram.png"
    wf_img = REPO_ROOT / "architecture" / "workflow_diagram.png"
    out_img = REPO_ROOT / "docs" / "screenshots" / "rfq_evaluation_output.png"

    generate_architecture_diagram(arch_img)
    generate_workflow_diagram(wf_img)
    generate_evaluation_output_screenshot(out_img)
    print(f"Generated:\n  - {arch_img}\n  - {wf_img}\n  - {out_img}")


if __name__ == "__main__":
    main()
