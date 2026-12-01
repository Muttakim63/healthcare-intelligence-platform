"""Synthetic unit-test fixtures only. Published results use the pinned CMS warehouse."""

import numpy as np
import pandas as pd
import pytest

from src.analysis import finance, statistics


def synthetic_filing(facility_id="000001", year=2024, **overrides):
    return {
        "facility_id": facility_id, "fiscal_end_year": year, "fiscal_start": f"{year}-01-01", "fiscal_end": f"{year}-12-31",
        "net_patient_revenue": 100, "operating_expenses": 80, "patient_service_income": 20,
        "reported_patient_service_income": 20, "patient_service_operating_margin": 0.2,
        "net_income": 21, "total_costs": 60, "beds": 49, "inpatient_days": 20,
        "available_bed_days": 40, "all_class_discharges": 3, "bed_occupancy": 0.5,
        "occupancy_status": "eligible", "total_cost_per_inpatient_day": 3, "total_cost_per_inpatient_discharge": 20,
        "op22_fraction": None, "op22_status": "no_exact_window", "op18b_minutes": None, "op18b_status": "no_exact_window",
        "hospital_type": "Acute Care Hospitals", "revenue_yoy_fraction": None, **overrides,
    }


def test_exact_ids_bed_tier_and_metric_specific_eligibility():
    rows = finance.prepare_annual(pd.DataFrame([
        synthetic_filing(),
        synthetic_filing("000002", beds=50, net_patient_revenue=0, patient_service_income=None,
                         patient_service_operating_margin=None, available_bed_days=10, bed_occupancy=None,
                         total_cost_per_inpatient_day=None, occupancy_status="above_capacity"),
        synthetic_filing("000003", beds=None, available_bed_days=None, bed_occupancy=None, occupancy_status="missing"),
    ]))
    assert rows["facility_id"].tolist() == ["000001", "000002", "000003"]
    assert rows.loc[0, "bed_tier"] == "1–49"
    assert rows.loc[1, "bed_tier"] == "50–149"
    assert pd.isna(rows.loc[2, "peer_group"])
    assert rows[finance.MARGIN].notna().tolist() == [True, False, True]
    assert rows[finance.OCCUPANCY].notna().tolist() == [True, False, False]
    assert rows[finance.COST_DAY].notna().tolist() == [True, False, True]
    assert rows[finance.COST_DISCHARGE].eq(20).all()


@pytest.mark.parametrize("records, message", [
    ([synthetic_filing(123456)], "Facility IDs must be text"),
    ([synthetic_filing(), synthetic_filing(fiscal_start="2024-01-02")], "Duplicate hospital/end-year"),
    ([synthetic_filing(fiscal_start="2024-04-01")], "350–380 day fiscal interval"),
    ([synthetic_filing(patient_service_operating_margin=0.3)], "does not reconcile"),
    ([synthetic_filing(op22_fraction=0, op22_status="suppressed")], "quality status disagree"),
])
def test_rejects_invalid_grain_or_values(records, message):
    with pytest.raises(ValueError, match=message):
        finance.prepare_annual(pd.DataFrame(records))


def test_weighted_margin_and_scenarios_use_identical_revenue_expense_pairs():
    rows = finance.prepare_annual(pd.DataFrame([
        synthetic_filing(),
        synthetic_filing("000002", net_patient_revenue=300, operating_expenses=90, patient_service_income=210,
                         patient_service_operating_margin=0.7),
        synthetic_filing("000003", net_patient_revenue=10_000, operating_expenses=None, patient_service_income=None,
                         patient_service_operating_margin=None),
    ]))
    assert finance.weighted_rate(rows, finance.MARGIN) == {
        "paired_numerator": 230, "paired_denominator": 400, "weighted_rate": 0.575,
    }
    basis, grid = finance.scenario_grid(rows)
    assert basis["n_hospitals"] == 2
    assert basis["observed_expense_usd"] == 170
    baseline = grid.loc[grid["status"].eq("observed_baseline")].iloc[0]
    assert baseline["scenario_margin"] == 0.575
    assert baseline["margin_change"] == 0
    shock = grid.loc[grid["revenue_assumption"].eq(-0.02) & grid["expense_assumption"].eq(0.03)].iloc[0]
    assert shock["scenario_margin"] == pytest.approx((392 - 175.1) / 392)


def test_yoy_pairs_only_adjacent_ccn_and_contiguous_intervals():
    rows = finance.prepare_annual(pd.DataFrame([
        synthetic_filing("000001", 2023),
        synthetic_filing("000001", net_patient_revenue=125, operating_expenses=100, patient_service_income=25,
                         revenue_yoy_fraction=0.25, inpatient_days=24, bed_occupancy=0.6, total_cost_per_inpatient_day=2.5),
        synthetic_filing("000002", 2023), synthetic_filing("000002", fiscal_start="2024-01-15"),
        synthetic_filing("000003", 2022), synthetic_filing("000003"),
    ]))
    changes = finance.paired_changes(rows)
    assert changes["facility_id"].tolist() == ["000001"]
    assert changes.iloc[0][list(finance.CHANGE_METRICS)].to_numpy(dtype=float) == pytest.approx([0.25, 0.25, 0, 0.1])
    assert finance.forecast_history(rows)["longest_compatible_eligible_history"] == 2


def test_quality_coverage_counts_zero_suppression_and_same_year_different_dates_separately():
    rows = finance.prepare_annual(pd.DataFrame([
        synthetic_filing("000001", 2023, op22_fraction=0, op22_status="reported_numeric"),
        synthetic_filing("000002", 2023, op22_status="suppressed"),
        synthetic_filing("000003", 2023, fiscal_start="2022-10-01", fiscal_end="2023-09-30"),
    ]))
    quality = pd.DataFrame({"measure_id": ["OP_22"] * 3, "window_start": ["2023-01-01"] * 3,
                            "window_end": ["2023-12-31"] * 3,
                            "score_status": ["reported_numeric", "suppressed", "reported_numeric"],
                            "fiscal_alignment": ["exact_window", "exact_window", "same_end_year_different_window"],
                            "facility_rows": [1, 1, 1]})
    coverage = statistics.quality_window_coverage(rows, quality).iloc[0]
    assert coverage["annual_hospitals_in_end_year"] == 3
    assert coverage["annual_hospitals_with_window"] == 2
    assert coverage["exact_annual_matches"] == 2
    assert coverage["numeric_annual_matches"] == coverage["annual_suppressed"] == 1
    assert coverage["median_numeric_score"] == 0

    rows.loc[2, ["op22_fraction", "op22_status"]] = [0.01, "reported_numeric"]
    with pytest.raises(ValueError, match="outside the published OP_22 windows"):
        statistics.quality_window_coverage(rows, quality)


def test_sign_probabilities_remain_representable_for_extreme_paired_results():
    n = 1500
    changes = pd.DataFrame({"fiscal_end_year": [2024] * n, **{metric: np.ones(n) for metric in finance.CHANGE_METRICS}})
    estimates = statistics.year_over_year_estimates(changes)
    assert np.allclose(estimates["log10_p_value"], (1 - n) * np.log10(2))
    assert np.allclose(estimates["log10_p_holm"], (1 - n) * np.log10(2) + np.log10(4))
