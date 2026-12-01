"""Facility-level inference for one exact window or one contiguous transition."""

import math

import numpy as np
import pandas as pd
from scipy import stats
from scipy.special import logsumexp
from statsmodels.api import OLS, add_constant
from statsmodels.stats.outliers_influence import variance_inflation_factor
from statsmodels.stats.multitest import multipletests

from .finance import BED_TIERS, CHANGE_METRICS, EXPENSE, MARGIN, MEASURES, MIN_PEERS, OCCUPANCY

RESAMPLES = 1999
SEED = 64291
CONFIDENCE_LEVEL = 0.95
ACUTE = "Acute Care Hospitals"
CRITICAL = "Critical Access Hospitals"


def exact_window(rows: pd.DataFrame, start, end) -> pd.DataFrame:
    return rows.loc[rows["fiscal_start"].eq(pd.Timestamp(start)) & rows["fiscal_end"].eq(pd.Timestamp(end))]


def dominant_window(latest: pd.DataFrame) -> tuple[pd.Timestamp, pd.Timestamp]:
    sizes = latest.groupby(["fiscal_start", "fiscal_end"], sort=True).size()
    return sizes.idxmax()


def quality_window_coverage(annual: pd.DataFrame, quality: pd.DataFrame) -> pd.DataFrame:
    """Keep source availability distinct from exact-window annual filing coverage."""
    records = []
    for (measure, start, end), source in quality.groupby(["measure_id", "window_start", "window_end"]):
        if measure not in MEASURES:
            raise ValueError(f"The dbt quality mart contains an unsupported Phase 5 measure {measure}")
        score, status = MEASURES[measure]
        end_year = pd.Timestamp(end).year
        fiscal = exact_window(annual, start, end)
        numeric = fiscal[score].notna()
        exact_source = source.loc[source["fiscal_alignment"].eq("exact_window")]
        annual_by_status = fiscal[status].value_counts().drop(labels="no_exact_window", errors="ignore")
        source_by_status = exact_source.groupby("score_status")["facility_rows"].sum()
        if annual_by_status.gt(source_by_status.reindex(annual_by_status.index, fill_value=0)).any():
            raise ValueError(f"Annual scorecard exceeds exact source coverage for {measure} {start}–{end}")

        record = {"measure_id": measure, "window_start": start, "window_end": end,
                  "annual_hospitals_in_end_year": int(annual["fiscal_end_year"].eq(end_year).sum()),
                  "annual_hospitals_with_window": len(fiscal), "published_quality_hospitals": int(source["facility_rows"].sum()),
                  "source_numeric": int(source.loc[source["score_status"].eq("reported_numeric"), "facility_rows"].sum()),
                  "exact_annual_matches": int(annual_by_status.sum()), "numeric_annual_matches": int(numeric.sum()),
                  "annual_no_exact_quality_row": int(fiscal[status].eq("no_exact_window").sum()),
                  "annual_suppressed": int(fiscal[status].eq("suppressed").sum()),
                  "annual_unavailable": int(fiscal[status].eq("unavailable").sum()),
                  "annual_other_nonnumeric": int(annual_by_status.sum() - numeric.sum()
                                                 - fiscal[status].isin(["suppressed", "unavailable"]).sum()),
                  "median_numeric_score": fiscal[score].median(),
                  "margin_n_with_numeric_score": int(fiscal.loc[numeric, MARGIN].count()),
                  "margin_n_without_numeric_score": int(fiscal.loc[~numeric, MARGIN].count()),
                  "median_margin_with_numeric_score": fiscal.loc[numeric, MARGIN].median(),
                  "median_margin_without_numeric_score": fiscal.loc[~numeric, MARGIN].median()}
        for alignment in ("exact_window", "same_end_year_different_window", "different_end_year", "no_fiscal_facility"):
            record[f"source_{alignment}"] = int(source.loc[source["fiscal_alignment"].eq(alignment), "facility_rows"].sum())
        records.append(record)
    for measure, (score, status) in MEASURES.items():
        if sum(record["exact_annual_matches"] for record in records if record["measure_id"] == measure) != int(
            annual[status].ne("no_exact_window").sum()
        ) or sum(record["numeric_annual_matches"] for record in records if record["measure_id"] == measure) != int(
            annual[score].count()
        ):
            raise ValueError(f"A scorecard quality observation falls outside the published {measure} windows")
    return pd.DataFrame.from_records(records, columns=list(records[0]) if records else [
        "measure_id", "window_start", "window_end",
    ])


def _bootstrap_ci(data, statistic, *, paired):
    result = stats.bootstrap(
        data, statistic, paired=paired, vectorized=True, n_resamples=RESAMPLES, batch=64,
        confidence_level=CONFIDENCE_LEVEL, method="percentile", random_state=SEED,
    ).bootstrap_distribution
    finite = result[np.isfinite(result)]
    if finite.size < math.ceil(0.95 * RESAMPLES):
        return np.nan, np.nan
    return tuple(float(value) for value in np.quantile(finite, [0.025, 0.975]))


def _rank_correlation(x, y, axis=-1):
    a = stats.rankdata(x, axis=axis)
    b = stats.rankdata(y, axis=axis)
    a -= a.mean(axis=axis, keepdims=True)
    b -= b.mean(axis=axis, keepdims=True)
    numerator = (a * b).sum(axis=axis)
    denominator = np.sqrt((a**2).sum(axis=axis) * (b**2).sum(axis=axis))
    return np.divide(numerator, denominator, out=np.full_like(numerator, np.nan), where=denominator > 0)


def _adjust(frame, mask):
    frame["p_holm"] = np.nan
    valid = mask & frame["p_value"].notna()
    if valid.any():
        frame.loc[valid, "p_holm"] = multipletests(frame.loc[valid, "p_value"], method="holm")[1]
    return frame


def association_estimates(annual, anchor, windows):
    specifications = [
        ("Financial and utilization", None, anchor, MARGIN, OCCUPANCY),
        ("Financial and utilization", None, anchor, MARGIN, "all_class_discharges"),
    ]
    for window in windows.itertuples(index=False):
        score, _ = MEASURES[window.measure_id]
        specifications.extend(("Quality", window.measure_id, (window.window_start, window.window_end), predictor, score)
                              for predictor in (MARGIN, OCCUPANCY))

    records = []
    for family, measure, (start, end), x, y in specifications:
        exact = exact_window(annual, start, end)
        for population, cohort in (("All reporting hospitals", exact),
                                   ("Acute care only", exact.loc[exact["hospital_type"].eq(ACUTE)])):
            complete = cohort[[x, y]].dropna()
            result = {"family": family, "measure_id": measure, "window_start": start, "window_end": end,
                      "predictor": x, "outcome": y, "population": population, "n_in_exact_window": len(cohort),
                      "n": len(complete), "rho": np.nan, "ci_low": np.nan, "ci_high": np.nan, "p_value": np.nan,
                      "status": "insufficient_pairs_or_variation"}
            if len(complete) >= MIN_PEERS and complete.nunique().ge(2).all():
                a, b = complete[x].to_numpy(), complete[y].to_numpy()
                estimate = stats.spearmanr(a, b)
                low, high = _bootstrap_ci((a, b), _rank_correlation, paired=True)
                result.update(rho=estimate.statistic, ci_low=low, ci_high=high,
                              p_value=estimate.pvalue if population == "All reporting hospitals" else np.nan,
                              status="estimated" if np.isfinite(low) else "estimated_ci_unavailable")
            records.append(result)
    frame = pd.DataFrame(records)
    return _adjust(frame, frame["population"].eq("All reporting hospitals"))


def _difference_of_medians(a, b, axis=-1):
    return np.median(a, axis=axis) - np.median(b, axis=axis)


def small_hospital_margin_comparison(anchor_rows):
    cohort = anchor_rows.loc[anchor_rows["bed_tier"].eq(BED_TIERS[0])]
    acute, critical = (cohort.loc[cohort["hospital_type"].eq(kind), MARGIN].dropna().to_numpy()
                       for kind in (ACUTE, CRITICAL))
    result = {"n_acute": len(acute), "n_critical_access": len(critical), "status": "insufficient_pairs_or_variation"}
    if min(len(acute), len(critical)) < MIN_PEERS or np.unique(np.concatenate((acute, critical))).size < 2:
        return result
    test = stats.mannwhitneyu(acute, critical, alternative="two-sided", method="asymptotic")
    low, high = _bootstrap_ci((acute, critical), _difference_of_medians, paired=False)
    return {**result, "status": "estimated", "acute_median": float(np.median(acute)),
            "critical_access_median": float(np.median(critical)), "median_difference": float(_difference_of_medians(acute, critical)),
            "ci_low": low, "ci_high": high, "rank_biserial": 2 * float(test.statistic) / (len(acute) * len(critical)) - 1,
            "p_value": float(test.pvalue)}


def year_over_year_estimates(changes):
    records = []
    for year, cohort in changes.groupby("fiscal_end_year"):
        for metric in CHANGE_METRICS:
            values = cohort[metric].dropna().to_numpy()
            n_positive = int(np.count_nonzero(values > 0))
            n_negative = int(np.count_nonzero(values < 0))
            low, high = _bootstrap_ci((values,), np.median, paired=False) if len(values) >= MIN_PEERS else (np.nan, np.nan)
            log10_p = np.nan
            n_nonzero = n_positive + n_negative
            if len(values) >= MIN_PEERS and n_nonzero:
                tail = stats.binom.logpmf(np.arange(min(n_positive, n_negative) + 1), n_nonzero, 0.5)
                log10_p = min(0.0, (np.log(2) + logsumexp(tail)) / np.log(10))
            records.append({"fiscal_end_year": year, "metric": metric, "n_contiguous": len(cohort), "n": len(values),
                            "n_positive": n_positive, "n_negative": n_negative, "n_ties": len(values) - n_positive - n_negative,
                            "median_change": float(np.median(values)) if len(values) else np.nan,
                            "ci_low": low, "ci_high": high, "log10_p_value": log10_p})
    columns = ["fiscal_end_year", "metric", "n_contiguous", "n", "n_positive", "n_negative", "n_ties",
               "median_change", "ci_low", "ci_high", "log10_p_value"]
    frame = pd.DataFrame(records, columns=columns)
    frame["log10_p_holm"] = np.nan
    for _, subset in frame.groupby("fiscal_end_year"):
        log_p = subset["log10_p_value"].dropna().sort_values()
        adjusted = np.maximum.accumulate(log_p.to_numpy() + np.log10(np.arange(len(log_p), 0, -1)))
        frame.loc[log_p.index, "log10_p_holm"] = np.minimum(0, adjusted)
    return frame


def cost_driver_model(anchor_rows):
    """Fit an observed-window log expense model with HC3 standard errors."""
    continuous = {"log_inpatient_days": "inpatient_days", "log_beds": "beds"}
    fields = [EXPENSE, *continuous.values()]
    categories = ["hospital_type", "owner_group", "state_group"]
    positive = anchor_rows[fields].gt(0).all(axis=1)
    credible_days = ~anchor_rows["occupancy_status"].isin(["above_capacity", "zero_capacity"])
    reported = anchor_rows[["hospital_type", "ownership", "state_code"]].notna().all(axis=1)
    sample = anchor_rows.loc[positive & credible_days & reported].copy()
    owner = sample["ownership"].astype("string")
    sample["owner_group"] = np.select(
        [owner.str.startswith("Government").to_numpy(dtype=bool),
         owner.str.startswith("Voluntary non-profit").to_numpy(dtype=bool), owner.eq("Proprietary").to_numpy(dtype=bool)],
        ["Government", "Voluntary nonprofit", "Proprietary"], default="Other reported ownership",
    )
    states = sample["state_code"]
    sample["state_group"] = states.where(states.map(states.value_counts()).ge(20), "Other reported jurisdictions")
    # Drop sparse joint support until all retained categorical levels have at least 20 observations.
    while not sample.empty:
        enough = pd.concat([sample[key].map(sample[key].value_counts()).ge(20) for key in categories], axis=1).all(axis=1)
        if enough.all():
            break
        sample = sample.loc[enough]
    metadata = {"anchor_n": len(anchor_rows), "positive_volume_and_expense_n": int(positive.sum()),
                "before_category_filter_n": int((positive & credible_days & reported).sum()), "model_n": len(sample),
                "minimum_category_n": 20, "specifications": {}}
    if len(sample) < 100:
        return {**metadata, "status": "insufficient_sample"}, _empty_cost_model()

    logs = pd.DataFrame({label: np.log(sample[field]) for label, field in continuous.items()})
    design = add_constant(pd.concat([logs, pd.get_dummies(sample[categories], drop_first=True, dtype=float)], axis=1),
                          has_constant="add")
    outcome = np.log(sample[EXPENSE])
    lower, upper = sample[EXPENSE].quantile([0.01, 0.99])
    records = []
    subsets = {"primary": sample.index, "trim_expense_p01_p99": sample.loc[sample[EXPENSE].between(lower, upper)].index}
    for label, index in subsets.items():
        x = design.loc[index]
        if len(x) <= x.shape[1] or np.linalg.matrix_rank(x.to_numpy()) < x.shape[1]:
            metadata["specifications"][label] = {"n": len(x), "status": "rank_deficient"}
            continue
        model = OLS(outcome.loc[index], x).fit(cov_type="HC3")
        intervals = model.conf_int()
        if not np.isfinite(intervals.to_numpy()).all():
            metadata["specifications"][label] = {"n": len(x), "status": "hc3_interval_unavailable"}
            continue
        cooks = model.get_influence().cooks_distance[0]
        metadata["specifications"][label] = {"n": len(x), "status": "estimated", "parameters": int(x.shape[1]),
                                             "adjusted_r_squared_log_scale": float(model.rsquared_adj),
                                             "volume_predictor_vif": {
                                                 term: float(variance_inflation_factor(x.to_numpy(), x.columns.get_loc(term)))
                                                 for term in continuous
                                             },
                                             "cooks_distance_over_4_over_n": int(np.count_nonzero(cooks > 4 / len(x)))}
        records.extend({"specification": label, "term": term, "coefficient": model.params[term],
                        "ci_low_hc3": intervals.loc[term, 0], "ci_high_hc3": intervals.loc[term, 1],
                        "p_value_hc3": model.pvalues[term]} for term in x.columns)
    metadata["trim_expense_bounds_usd"] = [float(lower), float(upper)]
    metadata["status"] = metadata["specifications"]["primary"]["status"]
    return metadata, pd.DataFrame.from_records(records, columns=_empty_cost_model().columns)


def _empty_cost_model():
    return pd.DataFrame(columns=["specification", "term", "coefficient", "ci_low_hc3", "ci_high_hc3", "p_value_hc3"])
