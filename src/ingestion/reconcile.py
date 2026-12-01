"""Resolve exact copies and flag fiscal periods that require a review."""

from collections import defaultdict
from itertools import combinations
from statistics import quantiles

from .profiling import FINANCIAL_SOURCE, QUALITY_SOURCE, REFERENCE_SOURCE, Profile, Record
from .schema import NONNEGATIVE_COST, QUALITY_UNITS

COST_METRICS = sorted(NONNEGATIVE_COST | {"net_patient_revenue", "operating_expenses", "net_income"})


def _group(pairs, key):
    groups = defaultdict(list)
    for profile, record in pairs:
        groups[key(record)].append((profile, record))
    return groups


def _period_key(record: Record):
    return record.facility_id, record.start, record.end


def _duplicate_group(report, label, key, members, decision, variants=None, retained=None):
    group_key = "|".join(map(str, key))
    seen = set()
    for profile, record in members:
        if profile.dataset.key not in seen:
            profile.duplicate_groups[label] += 1
            seen.add(profile.dataset.key)
        report.append({
            "group_type": label,
            "group_key": group_key,
            "group_rows": len(members),
            "variants": variants,
            "input_key": profile.dataset.key,
            "source_record_number": record.number,
            "facility_id": record.facility_id,
            "report_record_number": record.values.get("report_record_number"),
            "measure_id": record.values.get("measure_id"),
            "period_start": record.start,
            "period_end": record.end,
            "decision": "keep_identical_representative" if record is retained else decision,
        })


def _select_unique(groups, report, label) -> None:
    for key, members in groups.items():
        if len(members) < 2:
            continue
        variants = len({record.fingerprint for _, record in members})
        if variants > 1:
            for _, record in members:
                record.status = "conflicting_duplicate"
            _duplicate_group(report, label, key, members, "quarantine_conflicting_values", variants)
            continue
        # Prefer the matching fiscal end year for exact copies across files.
        # Input and row order break ties among otherwise identical records.
        _, retained = min(members, key=lambda pair: (
            pair[1].end is not None and pair[0].dataset.catalog_year != pair[1].end.year,
            pair[0].dataset.key,
            pair[1].number,
        ))
        for _, record in members:
            if record is not retained:
                record.status = "exact_copy"
        _duplicate_group(report, label, key, members, "exclude_identical_copy", variants, retained)


def reconcile(profiles: list[Profile], start_year: int, end_year: int) -> list[dict]:
    report = []
    financial = []
    for profile in profiles:
        usable = [(profile, record) for record in profile.records if record.status == "usable"]
        source = profile.dataset.source
        if source == FINANCIAL_SOURCE:
            financial.extend(usable)
        elif source == REFERENCE_SOURCE:
            groups = _group(usable, lambda record: (record.facility_id,))
            _select_unique(groups, report, "duplicate_snapshot_facility")
        elif source == QUALITY_SOURCE:
            groups = _group(usable, lambda record: (*_period_key(record), record.values["measure_id"]))
            _select_unique(groups, report, "duplicate_measure_window")
    _reconcile_financial(financial, report, start_year, end_year)
    return report


def _reconcile_financial(financial, report, start_year, end_year) -> None:
    _select_unique(_group(financial, _period_key), report, "duplicate_fiscal_period")

    by_record_number = _group(financial, lambda record: (record.values["report_record_number"],))
    for key, members in by_record_number.items():
        if len({_period_key(record) for _, record in members}) > 1:
            _block_usable(members, "report_record_number_conflict")
            _duplicate_group(report, "report_record_number_conflict", key, members, "quarantine_reused_record_number")

    by_year = _group(financial, lambda record: (record.facility_id, record.end.year))
    for key, members in by_year.items():
        if len({_period_key(record) for _, record in members}) > 1:
            _duplicate_group(report, "multiple_periods_in_fiscal_end_year", key, members, "review_as_separate_periods")

    by_hospital = defaultdict(lambda: defaultdict(list))
    for profile, record in financial:
        by_hospital[record.facility_id][(record.start, record.end)].append((profile, record))
    for ccn, periods in by_hospital.items():
        for left, right in combinations(sorted(periods), 2):
            if right[0] <= left[1]:
                members = periods[left] + periods[right]
                _block_usable(members, "overlapping_fiscal_period")
                _duplicate_group(
                    report, "overlapping_fiscal_period", (ccn, *left, *right),
                    members, "exclude_overlapping_periods_from_matches",
                )

    for _, record in financial:
        if record.status == "usable" and not start_year <= record.end.year <= end_year:
            record.status = "outside_requested_fiscal_end_years"


def _block_usable(members, status):
    for _, record in members:
        if record.status == "usable":
            record.status = status


def flag_outliers(profiles: list[Profile]) -> list[dict]:
    groups = defaultdict(list)
    for profile in profiles:
        source = profile.dataset.source
        for record in profile.records:
            if record.status != "usable":
                continue
            if source == FINANCIAL_SOURCE:
                for metric in COST_METRICS:
                    value = record.values[metric]
                    if value is not None:
                        groups[(source, str(record.end.year), metric)].append((profile, record, value))
            elif source == QUALITY_SOURCE and record.values["score"] is not None:
                measure = record.values["measure_id"]
                if measure in QUALITY_UNITS:
                    window = f"{record.start}/{record.end}"
                    groups[(source, window, measure)].append((profile, record, record.values["score"]))

    bounds = []
    for (source, cohort, field), observations in sorted(groups.items()):
        lower = upper = None
        flagged = 0
        status = "fewer_than_20_values"
        if len(observations) >= 20:
            q1, _, q3 = quantiles([row[2] for row in observations], n=4, method="inclusive")
            iqr = q3 - q1
            status = "zero_interquartile_range"
            if iqr > 0:
                status = "screened"
                lower, upper = q1 - 3 * iqr, q3 + 3 * iqr
                for profile, record, value in observations:
                    if not lower <= value <= upper:
                        profile.issue(record, "statistical_outlier", field, value)
                        flagged += 1
        bounds.append({
            "source": source, "cohort": cohort, "field": field, "numeric_values": len(observations),
            "lower_bound": lower, "upper_bound": upper, "flagged": flagged, "screen_status": status,
        })
    return bounds
