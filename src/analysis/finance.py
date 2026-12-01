"""Annual financial cohorts, peer benchmarks and static margin scenarios."""

import numpy as np
import pandas as pd

MARGIN = "patient_service_operating_margin"
OCCUPANCY = "bed_occupancy"
COST_DAY = "total_cost_per_inpatient_day"
COST_DISCHARGE = "total_cost_per_inpatient_discharge"
REVENUE = "net_patient_revenue"
EXPENSE = "operating_expenses"
RATES = {
    MARGIN: ("patient_service_income", REVENUE),
    OCCUPANCY: ("inpatient_days", "available_bed_days"),
    COST_DAY: ("total_costs", "inpatient_days"),
    COST_DISCHARGE: ("total_costs", "all_class_discharges"),
}
MEASURES = {
    "OP_22": ("op22_fraction", "op22_status"),
    "OP_18B": ("op18b_minutes", "op18b_status"),
}
DESCRIPTIVE_METRICS = (
    REVENUE, EXPENSE, "net_income", "total_costs", "beds", "inpatient_days",
    "available_bed_days", "all_class_discharges", *RATES,
)
PEER_METRICS = (MARGIN, OCCUPANCY, COST_DAY, COST_DISCHARGE)
CHANGE_METRICS = ("revenue_change", "expense_change", "margin_change", "occupancy_change")
MIN_PEERS = 25
BED_TIERS = ("1–49", "50–149", "150–299", "300+")
MARGIN_BANDS = ("Below 0%", "0% to below 5%", "5% or above")
ONE_DAY = pd.Timedelta(days=1)


def _check_numeric(actual, expected, field):
    if not np.allclose(actual, expected, rtol=1e-9, atol=1e-10, equal_nan=True):
        raise ValueError(f"{field} does not reconcile to the eligible dbt components")


def prepare_annual(records: pd.DataFrame) -> pd.DataFrame:
    """Validate one full-length filing per CCN/end year and the dbt metric contracts."""
    rows = records.copy()
    if not rows["facility_id"].map(lambda value: isinstance(value, str)).all():
        raise ValueError("Facility IDs must be text")
    rows["facility_id"] = rows["facility_id"].astype("string")
    if not rows["facility_id"].str.fullmatch(r"[A-Z0-9]{6}").all():
        raise ValueError("Expected six-character CMS facility IDs")
    if rows.duplicated(["facility_id", "fiscal_end_year"]).any():
        raise ValueError("Duplicate hospital/end-year records in the annual cohort")
    for column in ("fiscal_start", "fiscal_end"):
        rows[column] = pd.to_datetime(rows[column], errors="raise")
    period_days = (rows["fiscal_end"] - rows["fiscal_start"]).dt.days + 1
    if not period_days.between(350, 380).all() or not rows["fiscal_end"].dt.year.eq(rows["fiscal_end_year"]).all():
        raise ValueError("Annual records must have a valid 350–380 day fiscal interval and matching end year")

    for field in (*DESCRIPTIVE_METRICS, "patient_service_income", "reported_patient_service_income",
                  "revenue_yoy_fraction", *(score for score, _ in MEASURES.values())):
        rows[field] = pd.to_numeric(rows[field], errors="raise").astype(float)
        if np.isinf(rows[field]).any():
            raise ValueError(f"Nonfinite {field} in the annual cohort")

    revenue, expense, costs = (rows[column] for column in (REVENUE, EXPENSE, "total_costs"))
    days, capacity, discharges, beds = (
        rows[column] for column in ("inpatient_days", "available_bed_days", "all_class_discharges", "beds")
    )
    if any(value.lt(0).any() for value in (days, capacity, discharges, beds)):
        raise ValueError("Negative utilization inputs in the annual cohort")
    margin_ok = revenue.gt(0) & expense.ge(0)
    income = (revenue - expense).where(margin_ok)
    occupancy_ok = capacity.gt(0) & days.le(capacity)
    cost_day_ok = costs.ge(0) & days.gt(0) & (capacity.isna() | days.le(capacity))
    _check_numeric(rows["patient_service_income"], income, "Patient-service income")
    for metric, expected in {
        MARGIN: income / revenue.where(margin_ok),
        OCCUPANCY: days.where(occupancy_ok) / capacity.where(occupancy_ok),
        COST_DAY: costs.where(cost_day_ok) / days.where(cost_day_ok),
        COST_DISCHARGE: costs.where(costs.ge(0)) / discharges.where(discharges.gt(0)),
    }.items():
        _check_numeric(rows[metric], expected, metric)

    for measure, (score, status) in MEASURES.items():
        if (rows[status].isna().any() or not rows[score].notna().eq(rows[status].eq("reported_numeric")).all()
                or rows[score].dropna().lt(0).any() or (measure == "OP_22" and rows[score].gt(1).any())):
            raise ValueError(f"Scorecard values and published quality status disagree for {measure}")

    rows["bed_tier"] = pd.cut(
        beds.where(beds.ge(1)), bins=[1, 50, 150, 300, np.inf], labels=BED_TIERS, right=False,
    ).astype("string")
    rows["margin_band"] = pd.cut(
        rows[MARGIN], bins=[-np.inf, 0, 0.05, np.inf], labels=MARGIN_BANDS, right=False,
    ).astype("string")
    rows["peer_group"] = rows["hospital_type"].astype("string") + " / " + rows["bed_tier"] + " beds"
    return rows.sort_values(["fiscal_end_year", "facility_id"]).reset_index(drop=True)


def weighted_rate(rows: pd.DataFrame, metric: str) -> dict:
    numerator, denominator = RATES[metric]
    paired = rows.loc[rows[metric].notna(), [numerator, denominator]]
    n, d = paired.sum(min_count=1)
    return {"paired_numerator": n, "paired_denominator": d, "weighted_rate": n / d if d > 0 else np.nan}


def cohort_coverage(rows: pd.DataFrame) -> pd.DataFrame:
    summary = []
    for year, cohort in rows.groupby("fiscal_end_year"):
        line5_pairs = cohort[["patient_service_income", "reported_patient_service_income"]].dropna()
        summary.append({
            "fiscal_end_year": int(year), "n_hospitals": len(cohort),
            "first_start": cohort["fiscal_start"].min(), "last_end": cohort["fiscal_end"].max(),
            "exact_fiscal_windows": len(cohort[["fiscal_start", "fiscal_end"]].drop_duplicates()),
            "no_roster": int((~cohort["has_roster"]).sum()), "unknown_bed_tier": int(cohort["bed_tier"].isna().sum()),
            "negative_expense": int(cohort[EXPENSE].lt(0).sum()), "nonpositive_revenue": int(cohort[REVENUE].le(0).sum()),
            "occupancy_above_capacity": int(cohort["occupancy_status"].eq("above_capacity").sum()),
            "occupancy_zero_capacity": int(cohort["occupancy_status"].eq("zero_capacity").sum()),
            "occupancy_missing_inputs": int(cohort["occupancy_status"].eq("missing").sum()),
            "line5_pairs": len(line5_pairs),
            "line5_difference_over_one_dollar": int((line5_pairs.iloc[:, 0] - line5_pairs.iloc[:, 1]).abs().gt(1).sum()),
        })
    return pd.DataFrame(summary)


def descriptive_statistics(rows: pd.DataFrame) -> pd.DataFrame:
    summary = []
    for year, cohort in rows.groupby("fiscal_end_year"):
        for metric in DESCRIPTIVE_METRICS:
            observed = cohort[metric].dropna()
            p05, q1, median, q3, p95 = observed.quantile([0.05, 0.25, 0.5, 0.75, 0.95])
            summary.append({
                "fiscal_end_year": int(year), "metric": metric, "n": len(observed),
                "missing_or_ineligible": len(cohort) - len(observed),
                "reported_total": observed.sum(min_count=1) if metric not in RATES and metric != "beds" else np.nan,
                "mean": observed.mean(), "standard_deviation": observed.std(), "p05": p05,
                "q1": q1, "median": median, "q3": q3, "p95": p95,
                "minimum": observed.min(), "maximum": observed.max(),
                **(weighted_rate(cohort, metric) if metric in RATES else {}),
            })
    return pd.DataFrame(summary)


def segment_comparisons(latest: pd.DataFrame) -> pd.DataFrame:
    dimensions = ("hospital_type", "ownership", "state_code", "bed_tier", "margin_band", "peer_group")
    records = []
    for dimension in dimensions:
        for label, group in latest.groupby(latest[dimension].fillna("Unknown"), sort=True):
            for metric in (REVENUE, EXPENSE, "all_class_discharges", *PEER_METRICS):
                if dimension == "margin_band" and metric == MARGIN:
                    continue
                observed = group[metric].dropna()
                enough = len(observed) >= MIN_PEERS and (dimension != "peer_group" or label != "Unknown")
                record = {"segmentation": dimension, "group": label, "metric": metric,
                          "n_hospitals": len(group), "n": len(observed), "eligible_for_benchmark": enough}
                if enough:
                    record.update(zip(("q1", "median", "q3"), observed.quantile([0.25, 0.5, 0.75])))
                    if metric in RATES:
                        record.update(weighted_rate(group, metric))
                records.append(record)
    columns = ["segmentation", "group", "metric", "n_hospitals", "n", "eligible_for_benchmark",
               "q1", "median", "q3", "paired_numerator", "paired_denominator", "weighted_rate"]
    return pd.DataFrame.from_records(records, columns=columns)


def peer_outliers(latest: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Use outer Tukey fences within classified type × bed tier cells."""
    metrics = (MARGIN, COST_DAY, COST_DISCHARGE)
    lineage = ["facility_id", "facility_name", "state_code", "fiscal_start", "fiscal_end", "peer_group",
               "cost_input_id", "cost_source_record_number", REVENUE, EXPENSE, "total_costs",
               "inpatient_days", "all_class_discharges"]
    flag_columns = [*lineage, "metric", "value", "lower_fence", "upper_fence", "direction", "iqr_beyond_fence"]
    flags = []
    assessed = {metric: {"metric": metric, "eligible_peers": 0, "eligible_hospitals": 0,
                         "low_flags": 0, "high_flags": 0} for metric in metrics}
    for _, group in latest.groupby("peer_group", dropna=True):
        for metric in metrics:
            observed = group[metric].dropna()
            if len(observed) < MIN_PEERS:
                continue
            q1, q3 = observed.quantile([0.25, 0.75])
            iqr = q3 - q1
            if iqr <= 0:
                continue
            lower, upper = q1 - 3 * iqr, q3 + 3 * iqr
            totals = assessed[metric]
            totals["eligible_peers"] += 1
            totals["eligible_hospitals"] += len(observed)
            for direction, mask, distance in (("low", observed.lt(lower), lower - observed),
                                              ("high", observed.gt(upper), observed - upper)):
                flagged = observed[mask]
                totals[f"{direction}_flags"] += len(flagged)
                if not flagged.empty:
                    flags.append(group.loc[flagged.index, lineage].assign(
                        metric=metric, value=flagged, lower_fence=lower, upper_fence=upper,
                        direction=direction, iqr_beyond_fence=distance[mask] / iqr,
                    ))
    if not flags:
        return pd.DataFrame(columns=flag_columns), pd.DataFrame(assessed.values())
    return (pd.concat(flags, ignore_index=True).sort_values(["metric", "iqr_beyond_fence", "facility_id"],
                                                            ascending=[True, False, True]),
            pd.DataFrame(assessed.values()))


def filing_extremes(annual: pd.DataFrame) -> pd.DataFrame:
    lineage = ["facility_id", "fiscal_end_year", "fiscal_start", "fiscal_end", "cost_input_id", "cost_source_record_number"]
    records = []
    for _, cohort in annual.groupby("fiscal_end_year"):
        for metric, largest in ((MARGIN, False), (COST_DAY, True), (COST_DISCHARGE, True)):
            ranked = cohort.loc[cohort[metric].notna()].sort_values([metric, "facility_id"], ascending=[not largest, True])
            if ranked.empty:
                continue
            row = ranked.iloc[0]
            numerator, denominator = RATES[metric]
            records.append({**row[lineage].to_dict(), "metric": metric, "value": row[metric],
                            "numerator": numerator, "numerator_value": row[numerator],
                            "denominator": denominator, "denominator_value": row[denominator]})
    return pd.DataFrame.from_records(records, columns=[*lineage, "metric", "value", "numerator", "numerator_value",
                                                       "denominator", "denominator_value"])


def _with_prior(rows, columns):
    ordered = rows.sort_values(["facility_id", "fiscal_end_year"])
    prior = ordered.groupby("facility_id")[["fiscal_end_year", "fiscal_end", *columns]].shift()
    contiguous = (ordered["fiscal_end_year"].eq(prior["fiscal_end_year"] + 1)
                  & ordered["fiscal_start"].eq(prior["fiscal_end"] + ONE_DAY))
    return ordered, prior, contiguous


def paired_changes(rows: pd.DataFrame) -> pd.DataFrame:
    current, prior, contiguous = _with_prior(rows, [REVENUE, EXPENSE, MARGIN, OCCUPANCY])
    changes = current.loc[contiguous, ["facility_id", "fiscal_end_year", "fiscal_start", "fiscal_end"]].copy()
    changes["prior_fiscal_end"] = prior.loc[contiguous, "fiscal_end"]
    for label, column in (("revenue_change", REVENUE), ("expense_change", EXPENSE)):
        previous = prior[column].where(prior[column].gt(0))
        changes[label] = ((current[column] - previous) / previous).where(current[column].ge(0)).loc[contiguous]
    for label, column in (("margin_change", MARGIN), ("occupancy_change", OCCUPANCY)):
        changes[label] = (current[column] - prior[column]).loc[contiguous]

    # The dbt revenue mart retains signed current revenue. Phase 5 growth excludes negative current values.
    prior_revenue = prior[REVENUE].where(contiguous & prior[REVENUE].gt(0))
    _check_numeric(current["revenue_yoy_fraction"], (current[REVENUE] - prior_revenue) / prior_revenue, "Prior revenue")
    return changes.sort_values(["fiscal_end_year", "facility_id"]).reset_index(drop=True)


def forecast_history(rows: pd.DataFrame) -> dict:
    current, prior, contiguous = _with_prior(rows, [MARGIN])
    eligible = current[MARGIN].notna()
    same_close = current["fiscal_end"].dt.strftime("%m-%d").eq(prior["fiscal_end"].dt.strftime("%m-%d"))
    compatible = contiguous & same_close & eligible & prior[MARGIN].notna()
    runs = (~compatible).groupby(current["facility_id"]).cumsum()
    lengths = current.groupby([current["facility_id"], runs]).cumcount().add(1).where(eligible, 0)
    years = sorted(int(year) for year in current["fiscal_end_year"].unique())
    qualified = int((lengths.ge(5) & current["fiscal_end_year"].eq(years[-1])).sum())
    return {
        "fiscal_end_years": years, "longest_compatible_eligible_history": int(lengths.max()),
        "hospitals_with_five_compatible_years_ending_latest": qualified,
        "required_history": 5, "required_hospitals": MIN_PEERS,
        "history_gate_met": qualified >= MIN_PEERS,
    }


def scenario_grid(latest: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    paired = latest.loc[latest[MARGIN].notna()]
    revenue = float(paired[REVENUE].sum(min_count=1))
    expense = float(paired[EXPENSE].sum(min_count=1))
    if not np.isfinite(revenue) or not np.isfinite(expense) or revenue <= 0:
        raise ValueError("A positive eligible revenue basis is required for scenarios")
    observed = (revenue - expense) / revenue
    base = {"n_hospitals": len(paired), "observed_revenue_usd": revenue, "observed_expense_usd": expense,
            "observed_margin": observed, "break_even_revenue_growth_under_expense_plus_3pct": expense * 1.03 / revenue - 1}
    scenarios = []
    for expense_change in (-0.03, 0.0, 0.03, 0.06):
        for revenue_change in (-0.02, 0.0, 0.02, 0.04):
            projected_revenue = revenue * (1 + revenue_change)
            projected_expense = expense * (1 + expense_change)
            margin = (projected_revenue - projected_expense) / projected_revenue
            scenarios.append({
                "status": "observed_baseline" if revenue_change == expense_change == 0 else "hypothetical",
                "revenue_assumption": revenue_change, "expense_assumption": expense_change,
                "scenario_revenue_usd": projected_revenue, "scenario_expense_usd": projected_expense,
                "scenario_patient_service_income_usd": projected_revenue - projected_expense,
                "scenario_margin": margin, "margin_change": margin - observed,
            })
    return base, pd.DataFrame(scenarios)
