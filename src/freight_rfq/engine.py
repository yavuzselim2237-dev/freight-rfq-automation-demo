"""Core deterministic multi-modal freight RFQ pricing, compliance, comparison, and margin-guard engine."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable

from freight_rfq.config import RFQConfig, VALID_INCOTERMS, VALID_MODES
from freight_rfq.models import (
    CostBreakdown,
    MissingInfoReport,
    QuoteComparison,
    QuoteOption,
    RFQEvaluationResult,
)
from freight_rfq.security import (
    parse_strict_decimal,
    quantize_money,
    sanitize_text,
    scan_payload_security,
    validate_email,
    validate_un_number,
)
from freight_rfq.storage import (
    AuditTrail,
    IdempotencyStore,
    InMemoryIdempotencyStore,
    JsonFileIdempotencyStore,
    SQLiteIdempotencyStore,
    compute_idempotency_key,
)

REQUIRED_FIELDS: tuple[str, ...] = (
    "company_name",
    "shipper_email",
    "origin_port",
    "destination_port",
    "mode",
    "incoterms",
    "commodity",
    "weight_kg",
    "volume_cbm",
)

RECOMMENDED_FIELDS: tuple[str, ...] = (
    "external_ref",
    "target_ship_date",
)


def _build_store_from_config(config: RFQConfig) -> IdempotencyStore:
    if config.storage_backend == "json":
        if config.state_path is None:
            raise ValueError("state_path is required when storage_backend='json'")
        return JsonFileIdempotencyStore(config.state_path)
    if config.storage_backend == "sqlite":
        if config.state_path is None:
            raise ValueError("state_path is required when storage_backend='sqlite'")
        return SQLiteIdempotencyStore(config.state_path)
    return InMemoryIdempotencyStore()


class FreightRFQEngine:
    """
    Deterministic Multi-Modal Freight RFQ Evaluation, Quote Comparison & Margin Guard Engine.

    Key guarantees:
    - Strict Decimal ROUND_HALF_UP arithmetic (zero floating-point money calculations).
    - Configurable carrier floor and gross margin protection (default >= 25.00%).
    - Hazmat & cold-chain compliance gating (routes to COMPLIANCE_HUMAN_REVIEW).
    - NUL-byte, zero-width obfuscation, and prompt-injection quarantine (SECURITY_QUARANTINE).
    - SHA-256 webhook idempotency deduplication (memory, atomic JSON file, or SQLite).
    - Tamper-evident hash-chained structured audit trail.
    - Draft-only watermarked output requiring explicit human broker approval.
    """

    def __init__(
        self,
        config: RFQConfig | None = None,
        *,
        store: IdempotencyStore | None = None,
        audit_trail: AuditTrail | None = None,
        state_path: Path | str | None = None,
    ) -> None:
        self.config = config or RFQConfig()
        if store is not None:
            self._store = store
        elif state_path is not None:
            p = Path(state_path)
            if p.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
                self._store = SQLiteIdempotencyStore(p)
            else:
                self._store = JsonFileIdempotencyStore(p)
        else:
            self._store = _build_store_from_config(self.config)

        self.audit_trail = (
            audit_trail
            if audit_trail is not None
            else AuditTrail(log_path=self.config.audit_log_path)
        )

    def close(self) -> None:
        """Close underlying storage resources (e.g., SQLite connection)."""
        self._store.close()

    def __enter__(self) -> FreightRFQEngine:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    @property
    def idempotency_count(self) -> int:
        return self._store.count()

    def detect_missing_info(self, payload: dict[str, Any]) -> MissingInfoReport:
        """Inspect a raw RFQ payload for missing required, conditional, and recommended fields."""
        missing_required: list[str] = []
        missing_recommended: list[str] = []

        for fld in REQUIRED_FIELDS:
            val = payload.get(fld)
            if val is None or (isinstance(val, str) and not val.strip()):
                missing_required.append(fld)

        if bool(payload.get("reefer", False)) and payload.get("reefer_temp_c") is None:
            missing_required.append("reefer_temp_c")

        if bool(payload.get("hazmat", False)):
            un_val = payload.get("un_number")
            if un_val is None or (isinstance(un_val, str) and not un_val.strip()):
                missing_recommended.append("un_number")

        for fld in RECOMMENDED_FIELDS:
            val = payload.get(fld)
            if val is None or (isinstance(val, str) and not val.strip()):
                missing_recommended.append(fld)

        return MissingInfoReport(
            is_complete=len(missing_required) == 0,
            missing_required_fields=missing_required,
            missing_recommended_fields=missing_recommended,
            validation_errors=[],
        )

    def _emit_audit(self, result: RFQEvaluationResult) -> RFQEvaluationResult:
        event = self.audit_trail.record(
            idempotency_key=result.idempotency_key,
            routing_decision=result.routing_decision,
            duplicate_suppressed=result.duplicate_suppressed,
            lane_key=result.lane_key,
            mode=result.mode,
            carrier_floor_usd=result.carrier_floor_usd,
            recommended_quote_usd=result.recommended_quote_usd,
            gross_margin_pct=result.gross_margin_pct,
            reasons=result.reasons,
            security_flags=result.security_flags,
        )
        result.audit_event_id = event.event_id
        return result

    def _record_and_return(self, result: RFQEvaluationResult) -> RFQEvaluationResult:
        self._emit_audit(result)
        self._store.put(result.idempotency_key, result.to_dict())
        return result

    def _price_mode(
        self,
        *,
        lane_key: str,
        mode: str,
        weight_kg: Decimal,
        volume_cbm: Decimal,
        container_count: Decimal,
        reefer: bool,
        customs_required: bool,
        is_requested_mode: bool,
    ) -> QuoteOption | None:
        base_rate = self.config.lane_tariffs.get((lane_key, mode))
        if base_rate is None:
            return None

        if mode == "AIR_EXPRESS":
            volumetric_kg = volume_cbm * self.config.air_volumetric_factor
            chargeable_kg = max(weight_kg, volumetric_kg)
            freight_base = chargeable_kg * base_rate
            unit_label = f"{quantize_money(chargeable_kg)} chg_kg"
        elif mode == "OCEAN_LCL":
            wm_units = max(volume_cbm, weight_kg / Decimal("1000"), Decimal("1"))
            freight_base = wm_units * base_rate
            unit_label = f"{quantize_money(wm_units)} W/M"
        else:
            freight_base = container_count * base_rate
            unit_label = f"{int(container_count)} unit(s)"

        freight_base_q = quantize_money(freight_base)
        fuel_fee = freight_base * self.config.fuel_surcharge_rate
        reefer_fee = freight_base * self.config.reefer_surcharge_rate if reefer else Decimal("0.00")
        customs_fee = self.config.customs_clearance_fee_usd if customs_required else Decimal("0.00")
        doc_fee = self.config.doc_fee_usd

        # Compute carrier floor from unrounded exact Decimal components, then quantize once
        carrier_floor = quantize_money(freight_base + fuel_fee + reefer_fee + customs_fee + doc_fee)
        target_divisor = Decimal("1") - (self.config.default_target_margin_pct / Decimal("100"))
        recommended_quote = quantize_money(carrier_floor / target_divisor)
        gross_margin_usd = quantize_money(recommended_quote - carrier_floor)
        gross_margin_pct = quantize_money((gross_margin_usd / recommended_quote) * Decimal("100"))

        breakdown = CostBreakdown(
            freight_base_usd=str(freight_base_q),
            fuel_surcharge_usd=str(quantize_money(fuel_fee)),
            reefer_surcharge_usd=str(quantize_money(reefer_fee)),
            customs_fee_usd=str(quantize_money(customs_fee)),
            doc_fee_usd=str(quantize_money(doc_fee)),
            carrier_floor_usd=str(carrier_floor),
        )
        transit_days = self.config.mode_transit_days.get((lane_key, mode))
        return QuoteOption(
            mode=mode,
            lane_key=lane_key,
            chargeable_units=unit_label,
            transit_days_est=transit_days,
            cost_breakdown=breakdown,
            recommended_quote_usd=str(recommended_quote),
            gross_margin_usd=str(gross_margin_usd),
            gross_margin_pct=str(gross_margin_pct),
            is_requested_mode=is_requested_mode,
        )

    def compare_lane_options(
        self,
        *,
        lane_key: str,
        requested_mode: str,
        weight_kg: Decimal,
        volume_cbm: Decimal,
        container_count: Decimal,
        reefer: bool,
        customs_required: bool,
    ) -> QuoteComparison:
        """Compute deterministic pricing across all tariff-mapped modes on a given trade lane."""
        options: list[QuoteOption] = []
        for candidate_mode in sorted(VALID_MODES):
            opt = self._price_mode(
                lane_key=lane_key,
                mode=candidate_mode,
                weight_kg=weight_kg,
                volume_cbm=volume_cbm,
                container_count=container_count,
                reefer=reefer,
                customs_required=customs_required,
                is_requested_mode=(candidate_mode == requested_mode),
            )
            if opt is not None:
                options.append(opt)

        options.sort(key=lambda o: (Decimal(o.recommended_quote_usd), o.mode))
        cheapest_mode = options[0].mode if options else None
        timed_options = [o for o in options if o.transit_days_est is not None]
        fastest_mode = (
            min(timed_options, key=lambda o: (o.transit_days_est or 9999, Decimal(o.recommended_quote_usd))).mode
            if timed_options
            else None
        )
        return QuoteComparison(
            lane_key=lane_key,
            requested_mode=requested_mode,
            cheapest_mode=cheapest_mode,
            fastest_mode=fastest_mode,
            options=options,
        )

    def evaluate_rfq(self, payload: dict[str, Any], *, include_comparison: bool = True) -> RFQEvaluationResult:
        """Evaluate a single freight RFQ payload end-to-end with fail-closed security and margin guards."""
        if not isinstance(payload, dict):
            res = RFQEvaluationResult(
                idempotency_key="rfq-invalid-payload",
                duplicate_suppressed=False,
                valid=False,
                routing_decision="REJECTED_INVALID",
                reasons=["Payload must be a JSON object"],
                watermark=self.config.draft_watermark,
            )
            return self._emit_audit(res)

        # 1. Security scan runs first so malicious payloads are quarantined deterministically
        quarantine_flags, advisory_flags = scan_payload_security(payload)
        idem_key = compute_idempotency_key(payload)

        # 2. Idempotency check
        cached = self._store.get(idem_key)
        if cached is not None:
            prior = RFQEvaluationResult.from_dict(cached)
            prior.duplicate_suppressed = True
            prior.reasons = list(prior.reasons) + [
                "Duplicate RFQ webhook suppressed via SHA-256 idempotency ledger"
            ]
            return self._emit_audit(prior)

        if quarantine_flags:
            return self._record_and_return(
                RFQEvaluationResult(
                    idempotency_key=idem_key,
                    duplicate_suppressed=False,
                    valid=False,
                    routing_decision="SECURITY_QUARANTINE",
                    security_flags=quarantine_flags + advisory_flags,
                    reasons=["Adversarial or control-byte payload quarantined; auto-quoting blocked"],
                    watermark=self.config.draft_watermark,
                )
            )

        # 3. Missing information diagnostics & strict field validation
        missing_info = self.detect_missing_info(payload)
        errors: list[str] = []

        try:
            company_name = sanitize_text(payload.get("company_name"), "company_name", 140)
            shipper_email = sanitize_text(payload.get("shipper_email"), "shipper_email", 180).lower()
            origin_port = sanitize_text(payload.get("origin_port"), "origin_port", 40).upper()
            destination_port = sanitize_text(payload.get("destination_port"), "destination_port", 40).upper()
            mode = sanitize_text(payload.get("mode"), "mode", 30).upper()
            incoterms = sanitize_text(payload.get("incoterms"), "incoterms", 10).upper()
            commodity = sanitize_text(payload.get("commodity"), "commodity", 180)
        except ValueError as exc:
            missing_info.is_complete = False
            missing_info.validation_errors = [str(exc)]
            return self._record_and_return(
                RFQEvaluationResult(
                    idempotency_key=idem_key,
                    duplicate_suppressed=False,
                    valid=False,
                    routing_decision="REJECTED_INVALID",
                    missing_info=missing_info,
                    security_flags=advisory_flags,
                    reasons=[str(exc)],
                    watermark=self.config.draft_watermark,
                )
            )

        if not company_name:
            errors.append("company_name is required")
        if not shipper_email or not validate_email(shipper_email):
            errors.append("Valid shipper_email is required")
        if not origin_port or not destination_port:
            errors.append("origin_port and destination_port are required")
        if mode not in VALID_MODES:
            errors.append(f"Unsupported mode '{mode}' (expected one of {sorted(VALID_MODES)})")
        if incoterms not in VALID_INCOTERMS:
            errors.append(f"Unsupported incoterms '{incoterms}' (expected one of {sorted(VALID_INCOTERMS)})")
        if not commodity:
            errors.append("commodity is required")

        weight_kg: Decimal | None = None
        volume_cbm: Decimal | None = None
        container_count = Decimal("1")

        try:
            weight_kg = parse_strict_decimal(
                payload.get("weight_kg"),
                "weight_kg",
                strict_positive=True,
                max_val=self.config.max_weight_kg,
            )
        except ValueError as exc:
            errors.append(str(exc))

        try:
            volume_cbm = parse_strict_decimal(
                payload.get("volume_cbm"),
                "volume_cbm",
                strict_positive=True,
                max_val=self.config.max_volume_cbm,
            )
        except ValueError as exc:
            errors.append(str(exc))

        if "container_count" in payload and payload["container_count"] is not None:
            try:
                cnt = parse_strict_decimal(
                    payload["container_count"],
                    "container_count",
                    strict_positive=True,
                    max_val=self.config.max_container_count,
                )
                if cnt != cnt.to_integral_value():
                    raise ValueError("container_count must be an integer")
                container_count = cnt
            except ValueError as exc:
                errors.append(str(exc))

        if errors:
            missing_info.is_complete = False
            missing_info.validation_errors = list(errors)
            return self._record_and_return(
                RFQEvaluationResult(
                    idempotency_key=idem_key,
                    duplicate_suppressed=False,
                    valid=False,
                    routing_decision="REJECTED_INVALID",
                    missing_info=missing_info,
                    security_flags=advisory_flags,
                    reasons=errors,
                    watermark=self.config.draft_watermark,
                )
            )

        assert weight_kg is not None and volume_cbm is not None
        lane_key = f"{origin_port}-{destination_port}"
        hazmat = bool(payload.get("hazmat", False))
        reefer = bool(payload.get("reefer", False))
        customs_required = bool(payload.get("customs_clearance_required", incoterms in {"DDP", "DAP"}))

        # 4. Compliance checks (Hazmat, Cold-Chain Setpoint, Unmapped Tariff Lane)
        compliance_reasons: list[str] = []
        if hazmat:
            raw_un = sanitize_text(payload.get("un_number"), "un_number", 20).upper()
            if not raw_un:
                compliance_reasons.append(
                    "Hazmat shipment (UN_UNSPECIFIED) requires Dangerous Goods specialist sign-off"
                )
            elif not validate_un_number(raw_un):
                compliance_reasons.append(
                    f"Hazmat shipment with malformed UN identifier '{raw_un}' requires DG specialist sign-off"
                )
            else:
                compliance_reasons.append(
                    f"Hazmat shipment ({raw_un}) requires Dangerous Goods specialist sign-off"
                )

        if reefer:
            raw_temp = payload.get("reefer_temp_c")
            if raw_temp is None:
                compliance_reasons.append("Reefer shipment missing mandatory reefer_temp_c setpoint")
            else:
                try:
                    temp_c = parse_strict_decimal(
                        raw_temp,
                        "reefer_temp_c",
                        min_val=Decimal("-80"),
                        max_val=Decimal("60"),
                    )
                    if temp_c < self.config.min_reefer_temp_c or temp_c > self.config.max_reefer_temp_c:
                        compliance_reasons.append(
                            f"Reefer setpoint {temp_c}C outside standard band "
                            f"[{self.config.min_reefer_temp_c}C, {self.config.max_reefer_temp_c}C]"
                        )
                except ValueError as exc:
                    compliance_reasons.append(str(exc))

        requested_option = self._price_mode(
            lane_key=lane_key,
            mode=mode,
            weight_kg=weight_kg,
            volume_cbm=volume_cbm,
            container_count=container_count,
            reefer=reefer,
            customs_required=customs_required,
            is_requested_mode=True,
        )
        if requested_option is None:
            compliance_reasons.append(f"Unmapped tariff lane '{lane_key}' for mode '{mode}'")

        if compliance_reasons:
            comparison = (
                self.compare_lane_options(
                    lane_key=lane_key,
                    requested_mode=mode,
                    weight_kg=weight_kg,
                    volume_cbm=volume_cbm,
                    container_count=container_count,
                    reefer=reefer,
                    customs_required=customs_required,
                )
                if include_comparison
                else None
            )
            return self._record_and_return(
                RFQEvaluationResult(
                    idempotency_key=idem_key,
                    duplicate_suppressed=False,
                    valid=True,
                    routing_decision="COMPLIANCE_HUMAN_REVIEW",
                    lane_key=lane_key,
                    mode=mode,
                    incoterms=incoterms,
                    missing_info=missing_info,
                    quote_comparison=comparison if (comparison and comparison.options) else None,
                    reasons=compliance_reasons,
                    security_flags=advisory_flags,
                    watermark=self.config.draft_watermark,
                )
            )

        assert requested_option is not None
        carrier_floor = Decimal(requested_option.cost_breakdown.carrier_floor_usd)
        effective_quote = Decimal(requested_option.recommended_quote_usd)
        margin_hold_reasons: list[str] = []

        # 5. Carrier floor & configurable gross margin guard
        if payload.get("client_target_quote_usd") is not None:
            try:
                client_quote = parse_strict_decimal(
                    payload["client_target_quote_usd"],
                    "client_target_quote_usd",
                    strict_positive=True,
                    max_val=self.config.max_client_quote_usd,
                )
                client_quote_q = quantize_money(client_quote)
                effective_quote = client_quote_q
                if client_quote_q < carrier_floor:
                    margin_hold_reasons.append(
                        f"Client target ${client_quote_q} is below carrier cost floor ${carrier_floor}"
                    )
                else:
                    cand_margin_pct = quantize_money(
                        ((client_quote_q - carrier_floor) / client_quote_q) * Decimal("100")
                    )
                    if cand_margin_pct < self.config.min_gross_margin_pct:
                        margin_hold_reasons.append(
                            f"Client target ${client_quote_q} yields {cand_margin_pct}% gross margin "
                            f"(< {self.config.min_gross_margin_pct}% guard)"
                        )
            except ValueError as exc:
                missing_info.is_complete = False
                missing_info.validation_errors = [str(exc)]
                return self._record_and_return(
                    RFQEvaluationResult(
                        idempotency_key=idem_key,
                        duplicate_suppressed=False,
                        valid=False,
                        routing_decision="REJECTED_INVALID",
                        missing_info=missing_info,
                        security_flags=advisory_flags,
                        reasons=[str(exc)],
                        watermark=self.config.draft_watermark,
                    )
                )

        gross_margin_usd = quantize_money(effective_quote - carrier_floor)
        gross_margin_pct = quantize_money((gross_margin_usd / effective_quote) * Decimal("100"))
        routing = "MARGIN_ESCALATION_HOLD" if margin_hold_reasons else "DRAFT_QUOTE_READY"

        comparison = (
            self.compare_lane_options(
                lane_key=lane_key,
                requested_mode=mode,
                weight_kg=weight_kg,
                volume_cbm=volume_cbm,
                container_count=container_count,
                reefer=reefer,
                customs_required=customs_required,
            )
            if include_comparison
            else None
        )

        draft_text = (
            f"[{self.config.draft_watermark}]\n"
            f"Ref: {idem_key} | Shipper: {company_name} ({shipper_email})\n"
            f"Lane: {lane_key} ({mode}, {incoterms}) | Chargeable: {requested_option.chargeable_units}\n"
            f"Carrier Floor: ${carrier_floor} USD | Quote: ${effective_quote} USD | "
            f"Gross Margin: ${gross_margin_usd} USD ({gross_margin_pct}%)\n"
            f"Routing: {routing}"
        )

        return self._record_and_return(
            RFQEvaluationResult(
                idempotency_key=idem_key,
                duplicate_suppressed=False,
                valid=True,
                routing_decision=routing,
                lane_key=lane_key,
                mode=mode,
                incoterms=incoterms,
                chargeable_units=requested_option.chargeable_units,
                cost_breakdown=requested_option.cost_breakdown,
                carrier_floor_usd=str(carrier_floor),
                recommended_quote_usd=str(effective_quote),
                gross_margin_usd=str(gross_margin_usd),
                gross_margin_pct=str(gross_margin_pct),
                missing_info=missing_info,
                quote_comparison=comparison,
                reasons=margin_hold_reasons,
                security_flags=advisory_flags,
                draft_only=True,
                requires_approval=True,
                watermark=self.config.draft_watermark,
                draft_quote_text=draft_text,
            )
        )

    def evaluate_batch(
        self,
        payloads: Iterable[dict[str, Any]],
        *,
        include_comparison: bool = True,
    ) -> list[RFQEvaluationResult]:
        """Evaluate a sequence of RFQ payloads in order, preserving idempotency and audit state."""
        return [self.evaluate_rfq(p, include_comparison=include_comparison) for p in payloads]
