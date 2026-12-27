"""Configuration and synthetic multi-modal lane tariff tables."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import os
from pathlib import Path
from typing import Mapping

DRAFT_WATERMARK = "DRAFT — REQUIRES BROKER APPROVAL BEFORE DISPATCH"

VALID_MODES: frozenset[str] = frozenset({
    "OCEAN_FCL_20",
    "OCEAN_FCL_40",
    "OCEAN_LCL",
    "AIR_EXPRESS",
    "ROAD_FTL",
})

VALID_INCOTERMS: frozenset[str] = frozenset({"EXW", "FOB", "CIF", "DAP", "DDP"})

# Synthetic base carrier floor costs (USD).
# OCEAN_FCL_* / ROAD_FTL: per container or truckload
# OCEAN_LCL: per W/M unit (max(CBM, metric tons, 1))
# AIR_EXPRESS: per chargeable kg (max(weight_kg, volume_cbm * 167))
DEFAULT_LANE_TARIFFS: dict[tuple[str, str], Decimal] = {
    ("ROTTERDAM-NEW_YORK", "OCEAN_FCL_20"): Decimal("1880.00"),
    ("ROTTERDAM-NEW_YORK", "OCEAN_FCL_40"): Decimal("2980.00"),
    ("ROTTERDAM-NEW_YORK", "OCEAN_LCL"): Decimal("118.00"),
    ("ROTTERDAM-NEW_YORK", "AIR_EXPRESS"): Decimal("4.55"),
    ("ANTWERP-MONTREAL", "OCEAN_FCL_20"): Decimal("1940.00"),
    ("ANTWERP-MONTREAL", "OCEAN_FCL_40"): Decimal("3120.00"),
    ("ANTWERP-MONTREAL", "OCEAN_LCL"): Decimal("122.00"),
    ("ANTWERP-MONTREAL", "AIR_EXPRESS"): Decimal("4.75"),
    ("HAMBURG-SAVANNAH", "OCEAN_FCL_20"): Decimal("1990.00"),
    ("HAMBURG-SAVANNAH", "OCEAN_FCL_40"): Decimal("3180.00"),
    ("HAMBURG-SAVANNAH", "OCEAN_LCL"): Decimal("126.00"),
    ("HAMBURG-SAVANNAH", "AIR_EXPRESS"): Decimal("4.90"),
    ("ROTTERDAM-MUNICH", "ROAD_FTL"): Decimal("1340.00"),
    ("ROTTERDAM-MUNICH", "AIR_EXPRESS"): Decimal("2.40"),
    ("SHANGHAI-LOS_ANGELES", "OCEAN_FCL_20"): Decimal("2240.00"),
    ("SHANGHAI-LOS_ANGELES", "OCEAN_FCL_40"): Decimal("3560.00"),
    ("SHANGHAI-LOS_ANGELES", "OCEAN_LCL"): Decimal("135.00"),
    ("SHANGHAI-LOS_ANGELES", "AIR_EXPRESS"): Decimal("5.40"),
}

# Synthetic transit-time estimates in calendar days for multi-modal quote comparison
DEFAULT_MODE_TRANSIT_DAYS: dict[tuple[str, str], int] = {
    ("ROTTERDAM-NEW_YORK", "OCEAN_FCL_20"): 14,
    ("ROTTERDAM-NEW_YORK", "OCEAN_FCL_40"): 14,
    ("ROTTERDAM-NEW_YORK", "OCEAN_LCL"): 18,
    ("ROTTERDAM-NEW_YORK", "AIR_EXPRESS"): 2,
    ("ANTWERP-MONTREAL", "OCEAN_FCL_20"): 13,
    ("ANTWERP-MONTREAL", "OCEAN_FCL_40"): 13,
    ("ANTWERP-MONTREAL", "OCEAN_LCL"): 17,
    ("ANTWERP-MONTREAL", "AIR_EXPRESS"): 2,
    ("HAMBURG-SAVANNAH", "OCEAN_FCL_20"): 16,
    ("HAMBURG-SAVANNAH", "OCEAN_FCL_40"): 16,
    ("HAMBURG-SAVANNAH", "OCEAN_LCL"): 20,
    ("HAMBURG-SAVANNAH", "AIR_EXPRESS"): 3,
    ("ROTTERDAM-MUNICH", "ROAD_FTL"): 2,
    ("ROTTERDAM-MUNICH", "AIR_EXPRESS"): 1,
    ("SHANGHAI-LOS_ANGELES", "OCEAN_FCL_20"): 18,
    ("SHANGHAI-LOS_ANGELES", "OCEAN_FCL_40"): 18,
    ("SHANGHAI-LOS_ANGELES", "OCEAN_LCL"): 23,
    ("SHANGHAI-LOS_ANGELES", "AIR_EXPRESS"): 3,
}


def _env_decimal(env: Mapping[str, str], key: str, default: str) -> Decimal:
    raw = env.get(key, "").strip()
    if not raw:
        return Decimal(default)
    try:
        val = Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid decimal for environment variable {key}: {raw!r}") from exc
    if not val.is_finite():
        raise ValueError(f"Non-finite decimal for environment variable {key}: {raw!r}")
    return val


@dataclass(frozen=True)
class RFQConfig:
    """Immutable configuration governing pricing, margin floors, compliance, and storage."""

    min_gross_margin_pct: Decimal = Decimal("25.00")
    default_target_margin_pct: Decimal = Decimal("28.00")
    fuel_surcharge_rate: Decimal = Decimal("0.08")
    reefer_surcharge_rate: Decimal = Decimal("0.22")
    customs_clearance_fee_usd: Decimal = Decimal("160.00")
    doc_fee_usd: Decimal = Decimal("75.00")
    min_reefer_temp_c: Decimal = Decimal("-30.0")
    max_reefer_temp_c: Decimal = Decimal("25.0")
    max_weight_kg: Decimal = Decimal("500000")
    max_volume_cbm: Decimal = Decimal("1000")
    max_container_count: Decimal = Decimal("500")
    max_client_quote_usd: Decimal = Decimal("10000000")
    air_volumetric_factor: Decimal = Decimal("167")
    draft_watermark: str = DRAFT_WATERMARK
    lane_tariffs: Mapping[tuple[str, str], Decimal] = field(
        default_factory=lambda: dict(DEFAULT_LANE_TARIFFS)
    )
    mode_transit_days: Mapping[tuple[str, str], int] = field(
        default_factory=lambda: dict(DEFAULT_MODE_TRANSIT_DAYS)
    )
    storage_backend: str = "memory"  # memory | json | sqlite
    state_path: Path | None = None
    audit_log_path: Path | None = None

    def __post_init__(self) -> None:
        if self.min_gross_margin_pct < Decimal("0") or self.min_gross_margin_pct >= Decimal("100"):
            raise ValueError("min_gross_margin_pct must be in [0, 100)")
        if self.default_target_margin_pct < self.min_gross_margin_pct or self.default_target_margin_pct >= Decimal("100"):
            raise ValueError("default_target_margin_pct must be >= min_gross_margin_pct and < 100")
        if self.min_reefer_temp_c > self.max_reefer_temp_c:
            raise ValueError("min_reefer_temp_c must be <= max_reefer_temp_c")
        if self.storage_backend not in {"memory", "json", "sqlite"}:
            raise ValueError(f"Unsupported storage_backend: {self.storage_backend!r}")

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> RFQConfig:
        env = os.environ if environ is None else environ
        backend = env.get("RFQ_STORAGE_BACKEND", "memory").strip().lower() or "memory"
        state_raw = env.get("RFQ_STATE_PATH", "").strip()
        audit_raw = env.get("RFQ_AUDIT_LOG_PATH", "").strip()
        return cls(
            min_gross_margin_pct=_env_decimal(env, "RFQ_MIN_GROSS_MARGIN_PCT", "25.00"),
            default_target_margin_pct=_env_decimal(env, "RFQ_DEFAULT_TARGET_MARGIN_PCT", "28.00"),
            fuel_surcharge_rate=_env_decimal(env, "RFQ_FUEL_SURCHARGE_RATE", "0.08"),
            reefer_surcharge_rate=_env_decimal(env, "RFQ_REEFER_SURCHARGE_RATE", "0.22"),
            customs_clearance_fee_usd=_env_decimal(env, "RFQ_CUSTOMS_FEE_USD", "160.00"),
            doc_fee_usd=_env_decimal(env, "RFQ_DOC_FEE_USD", "75.00"),
            min_reefer_temp_c=_env_decimal(env, "RFQ_MIN_REEFER_TEMP_C", "-30.0"),
            max_reefer_temp_c=_env_decimal(env, "RFQ_MAX_REEFER_TEMP_C", "25.0"),
            draft_watermark=env.get("RFQ_DRAFT_WATERMARK", DRAFT_WATERMARK).strip() or DRAFT_WATERMARK,
            storage_backend=backend,
            state_path=Path(state_raw) if state_raw else None,
            audit_log_path=Path(audit_raw) if audit_raw else None,
        )
