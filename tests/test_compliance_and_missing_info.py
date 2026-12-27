"""Tests for hazmat compliance, cold-chain setpoints, missing-info detection, and quote comparison."""
from __future__ import annotations

import unittest

import tests  # noqa: F401

from freight_rfq import FreightRFQEngine


def _base_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "external_ref": "COMP-01",
        "company_name": "Nordic BioCargo [SYNTHETIC]",
        "shipper_email": "cold@nordic-biocargo.example",
        "origin_port": "ANTWERP",
        "destination_port": "MONTREAL",
        "mode": "OCEAN_FCL_40",
        "incoterms": "CIF",
        "commodity": "Temperature controlled diagnostics",
        "weight_kg": "12000",
        "volume_cbm": "40.0",
        "container_count": 1,
    }
    payload.update(overrides)
    return payload


class TestComplianceAndMissingInfo(unittest.TestCase):
    def test_hazmat_with_and_without_un_number_routes_to_compliance_review(self) -> None:
        engine = FreightRFQEngine()
        res_un = engine.evaluate_rfq(_base_payload(external_ref="HAZ-1", hazmat=True, un_number="UN3480"))
        self.assertTrue(res_un.valid)
        self.assertEqual(res_un.routing_decision, "COMPLIANCE_HUMAN_REVIEW")
        self.assertTrue(any("UN3480" in r for r in res_un.reasons))

        res_no_un = engine.evaluate_rfq(_base_payload(external_ref="HAZ-2", hazmat=True))
        self.assertEqual(res_no_un.routing_decision, "COMPLIANCE_HUMAN_REVIEW")
        self.assertTrue(any("UN_UNSPECIFIED" in r for r in res_no_un.reasons))
        assert res_no_un.missing_info is not None
        self.assertIn("un_number", res_no_un.missing_info.missing_recommended_fields)

        res_bad_un = engine.evaluate_rfq(_base_payload(external_ref="HAZ-3", hazmat=True, un_number="BAD99"))
        self.assertEqual(res_bad_un.routing_decision, "COMPLIANCE_HUMAN_REVIEW")
        self.assertTrue(any("malformed UN" in r for r in res_bad_un.reasons))

    def test_reefer_setpoint_boundaries_and_missing_temp(self) -> None:
        engine = FreightRFQEngine()
        # Exact boundaries -30.0C and +25.0C must succeed and include 22% reefer surcharge
        low_ok = engine.evaluate_rfq(_base_payload(external_ref="R-LOW", reefer=True, reefer_temp_c=-30.0))
        self.assertEqual(low_ok.routing_decision, "DRAFT_QUOTE_READY")
        assert low_ok.cost_breakdown is not None
        self.assertNotEqual(low_ok.cost_breakdown.reefer_surcharge_usd, "0.00")

        high_ok = engine.evaluate_rfq(_base_payload(external_ref="R-HIGH", reefer=True, reefer_temp_c=25.0))
        self.assertEqual(high_ok.routing_decision, "DRAFT_QUOTE_READY")

        # Out-of-band -30.01C and +25.01C -> COMPLIANCE_HUMAN_REVIEW
        too_cold = engine.evaluate_rfq(_base_payload(external_ref="R-COLD", reefer=True, reefer_temp_c="-30.01"))
        self.assertEqual(too_cold.routing_decision, "COMPLIANCE_HUMAN_REVIEW")

        too_warm = engine.evaluate_rfq(_base_payload(external_ref="R-WARM", reefer=True, reefer_temp_c="25.01"))
        self.assertEqual(too_warm.routing_decision, "COMPLIANCE_HUMAN_REVIEW")

        # Missing setpoint when reefer=True
        missing_temp = engine.evaluate_rfq(_base_payload(external_ref="R-NONE", reefer=True))
        self.assertEqual(missing_temp.routing_decision, "COMPLIANCE_HUMAN_REVIEW")
        assert missing_temp.missing_info is not None
        self.assertIn("reefer_temp_c", missing_temp.missing_info.missing_required_fields)

    def test_unmapped_tariff_lane_routes_to_compliance_review(self) -> None:
        engine = FreightRFQEngine()
        res = engine.evaluate_rfq(
            _base_payload(external_ref="UNMAP-1", origin_port="OSLO", destination_port="SANTOS")
        )
        self.assertTrue(res.valid)
        self.assertEqual(res.routing_decision, "COMPLIANCE_HUMAN_REVIEW")
        self.assertTrue(any("Unmapped tariff lane" in r for r in res.reasons))

    def test_missing_information_detection_for_incomplete_payload(self) -> None:
        engine = FreightRFQEngine()
        res = engine.evaluate_rfq({
            "company_name": "Partial Shipper [SYNTHETIC]",
            "origin_port": "ROTTERDAM",
            "mode": "OCEAN_FCL_20",
        })
        self.assertFalse(res.valid)
        self.assertEqual(res.routing_decision, "REJECTED_INVALID")
        assert res.missing_info is not None
        self.assertFalse(res.missing_info.is_complete)
        for fld in ("shipper_email", "destination_port", "incoterms", "commodity", "weight_kg", "volume_cbm"):
            self.assertIn(fld, res.missing_info.missing_required_fields)
        self.assertIn("external_ref", res.missing_info.missing_recommended_fields)

    def test_multi_modal_quote_comparison(self) -> None:
        engine = FreightRFQEngine()
        res = engine.evaluate_rfq(
            _base_payload(
                external_ref="CMP-01",
                origin_port="ROTTERDAM",
                destination_port="NEW_YORK",
                mode="OCEAN_FCL_20",
                weight_kg="5000",
                volume_cbm="10.0",
            )
        )
        self.assertEqual(res.routing_decision, "DRAFT_QUOTE_READY")
        assert res.quote_comparison is not None
        modes_returned = {opt.mode for opt in res.quote_comparison.options}
        self.assertEqual(modes_returned, {"OCEAN_FCL_20", "OCEAN_FCL_40", "OCEAN_LCL", "AIR_EXPRESS"})
        self.assertEqual(res.quote_comparison.fastest_mode, "AIR_EXPRESS")
        self.assertEqual(res.quote_comparison.cheapest_mode, "OCEAN_LCL")
        requested_opts = [o for o in res.quote_comparison.options if o.is_requested_mode]
        self.assertEqual(len(requested_opts), 1)
        self.assertEqual(requested_opts[0].mode, "OCEAN_FCL_20")


if __name__ == "__main__":
    unittest.main(verbosity=2)
