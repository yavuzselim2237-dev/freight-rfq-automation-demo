"""Unit & boundary tests for multi-modal strict Decimal pricing and >=25% margin guard."""
from __future__ import annotations

from decimal import Decimal
import unittest

import tests  # noqa: F401 - ensures src/ is on sys.path

from freight_rfq import DRAFT_WATERMARK, FreightRFQEngine, RFQConfig


def _base_rfq(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "external_ref": "TEST-PRICE-01",
        "company_name": "NorthPort Industrial [SYNTHETIC]",
        "shipper_email": "ops@northport.example",
        "origin_port": "ROTTERDAM",
        "destination_port": "NEW_YORK",
        "mode": "OCEAN_FCL_20",
        "incoterms": "FOB",
        "commodity": "Precision bearings",
        "weight_kg": "8000",
        "volume_cbm": "20.0",
        "container_count": 1,
    }
    payload.update(overrides)
    return payload


class TestPricingAndMarginGuard(unittest.TestCase):
    def test_ocean_fcl_20_ddp_exact_decimal_breakdown(self) -> None:
        engine = FreightRFQEngine()
        res = engine.evaluate_rfq(
            _base_rfq(external_ref="FCL20-DDP", incoterms="DDP", customs_clearance_required=True)
        )
        self.assertTrue(res.valid)
        self.assertEqual(res.routing_decision, "DRAFT_QUOTE_READY")
        self.assertEqual(res.chargeable_units, "1 unit(s)")
        # 1880 * 1.08 + 160 + 75 = 2030.40 + 235 = 2265.40
        self.assertEqual(res.carrier_floor_usd, "2265.40")
        assert res.cost_breakdown is not None
        self.assertEqual(res.cost_breakdown.freight_base_usd, "1880.00")
        self.assertEqual(res.cost_breakdown.fuel_surcharge_usd, "150.40")
        self.assertEqual(res.cost_breakdown.customs_fee_usd, "160.00")
        self.assertEqual(res.cost_breakdown.doc_fee_usd, "75.00")
        # 2265.40 / 0.72 = 3146.3888... -> 3146.39
        self.assertEqual(res.recommended_quote_usd, "3146.39")
        self.assertEqual(res.gross_margin_usd, "880.99")
        self.assertEqual(res.gross_margin_pct, "28.00")
        self.assertIn(DRAFT_WATERMARK, res.draft_quote_text or "")

    def test_ocean_lcl_weight_vs_measure_and_minimum_one_wm(self) -> None:
        engine = FreightRFQEngine()
        # Volume wins: 3.5 CBM vs 1.2 metric tons
        vol_res = engine.evaluate_rfq(
            _base_rfq(external_ref="LCL-VOL", mode="OCEAN_LCL", weight_kg="1200", volume_cbm="3.5")
        )
        self.assertEqual(vol_res.chargeable_units, "3.50 W/M")
        # Weight wins: 4.5 metric tons vs 2.0 CBM
        wt_res = engine.evaluate_rfq(
            _base_rfq(external_ref="LCL-WT", mode="OCEAN_LCL", weight_kg="4500", volume_cbm="2.0")
        )
        self.assertEqual(wt_res.chargeable_units, "4.50 W/M")
        # Minimum 1.00 W/M
        min_res = engine.evaluate_rfq(
            _base_rfq(external_ref="LCL-MIN", mode="OCEAN_LCL", weight_kg="250", volume_cbm="0.4")
        )
        self.assertEqual(min_res.chargeable_units, "1.00 W/M")

    def test_air_express_volumetric_weight_167_kg_per_cbm(self) -> None:
        engine = FreightRFQEngine()
        # Volumetric = 1.5 * 167 = 250.50 kg > actual 120 kg
        res = engine.evaluate_rfq(
            _base_rfq(external_ref="AIR-VOL", mode="AIR_EXPRESS", weight_kg="120", volume_cbm="1.5")
        )
        self.assertTrue(res.valid)
        self.assertEqual(res.chargeable_units, "250.50 chg_kg")
        # 250.50 * 4.55 = 1139.775; * 1.08 = 1230.957; + 75 = 1305.957 -> 1305.96
        self.assertEqual(res.carrier_floor_usd, "1305.96")

    def test_multi_container_scaling(self) -> None:
        engine = FreightRFQEngine()
        res = engine.evaluate_rfq(
            _base_rfq(external_ref="FCL40-3X", mode="OCEAN_FCL_40", container_count=3)
        )
        self.assertEqual(res.chargeable_units, "3 unit(s)")
        # 3 * 2980 = 8940; * 1.08 = 9655.20; + 75 = 9730.20
        self.assertEqual(res.carrier_floor_usd, "9730.20")

    def test_margin_guard_exact_25_00_vs_24_99_boundary(self) -> None:
        engine = FreightRFQEngine()
        # ROTTERDAM-MUNICH ROAD_FTL (FOB, no customs): 1340 * 1.08 + 75 = 1522.20
        # Exact 25.00% margin: 1522.20 / 0.75 = 2029.60
        exact_25 = engine.evaluate_rfq(
            _base_rfq(
                external_ref="MARGIN-2500",
                origin_port="ROTTERDAM",
                destination_port="MUNICH",
                mode="ROAD_FTL",
                client_target_quote_usd="2029.60",
            )
        )
        self.assertEqual(exact_25.routing_decision, "DRAFT_QUOTE_READY")
        self.assertEqual(exact_25.gross_margin_pct, "25.00")

        # 2029.40 -> margin = (2029.40 - 1522.20) / 2029.40 = 24.9926...% -> 24.99% => HOLD
        below_25 = engine.evaluate_rfq(
            _base_rfq(
                external_ref="MARGIN-2499",
                origin_port="ROTTERDAM",
                destination_port="MUNICH",
                mode="ROAD_FTL",
                client_target_quote_usd="2029.40",
            )
        )
        self.assertEqual(below_25.routing_decision, "MARGIN_ESCALATION_HOLD")
        self.assertEqual(below_25.gross_margin_pct, "24.99")
        self.assertTrue(any("24.99%" in r for r in below_25.reasons))

    def test_client_target_below_carrier_floor_held(self) -> None:
        engine = FreightRFQEngine()
        res = engine.evaluate_rfq(
            _base_rfq(
                external_ref="SUB-FLOOR",
                origin_port="ROTTERDAM",
                destination_port="MUNICH",
                mode="ROAD_FTL",
                client_target_quote_usd="1400.00",
            )
        )
        self.assertTrue(res.valid)
        self.assertEqual(res.routing_decision, "MARGIN_ESCALATION_HOLD")
        self.assertTrue(Decimal(res.gross_margin_usd or "0") < Decimal("0"))
        self.assertTrue(any("below carrier cost floor" in r for r in res.reasons))

    def test_configurable_margin_guard_via_config_and_env(self) -> None:
        cfg = RFQConfig.from_env({
            "RFQ_MIN_GROSS_MARGIN_PCT": "30.00",
            "RFQ_DEFAULT_TARGET_MARGIN_PCT": "32.00",
        })
        engine = FreightRFQEngine(config=cfg)
        # 2029.60 gives 25.00% margin, which must HOLD under a 30.00% floor
        res = engine.evaluate_rfq(
            _base_rfq(
                external_ref="CFG-30",
                origin_port="ROTTERDAM",
                destination_port="MUNICH",
                mode="ROAD_FTL",
                client_target_quote_usd="2029.60",
            )
        )
        self.assertEqual(res.routing_decision, "MARGIN_ESCALATION_HOLD")
        self.assertIn("30.00%", res.reasons[0])

    def test_invalid_config_bounds_raise_value_error(self) -> None:
        with self.assertRaises(ValueError):
            RFQConfig(min_gross_margin_pct=Decimal("30.00"), default_target_margin_pct=Decimal("25.00"))
        with self.assertRaises(ValueError):
            RFQConfig(storage_backend="unsupported")


if __name__ == "__main__":
    unittest.main(verbosity=2)
