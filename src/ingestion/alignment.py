"""Compare provider identifiers and reporting intervals without joining fact rows."""

from collections import Counter, defaultdict
from itertools import combinations

from .profiling import FINANCIAL_SOURCE, QUALITY_SOURCE, REFERENCE_SOURCE, Profile
from .schema import QUALITY_UNITS

SOURCES = (FINANCIAL_SOURCE, REFERENCE_SOURCE, QUALITY_SOURCE)


def provider_alignment(profiles: list[Profile]) -> tuple[list[dict], list[dict]]:
    observed = {source: set() for source in SOURCES}
    usable = {source: set() for source in SOURCES}
    for profile in profiles:
        source = profile.dataset.source
        observed[source].update(row.facility_id for row in profile.records if row.facility_id)
        usable[source].update(row.facility_id for row in profile.records if row.status == "usable")

    summary, unmatched = [], []
    for left, right in combinations(SOURCES, 2):
        left_only = observed[left] - observed[right]
        right_only = observed[right] - observed[left]
        summary.append({
            "left_source": left, "right_source": right,
            "left_valid_ids": len(observed[left]), "right_valid_ids": len(observed[right]),
            "shared_ids": len(observed[left] & observed[right]),
            "left_only_ids": len(left_only), "right_only_ids": len(right_only),
            "shared_ids_with_usable_rows": len(usable[left] & usable[right]),
            "temporal_rule": "see_period_alignment" if REFERENCE_SOURCE not in (left, right) else "roster_as_of_only",
        })
        for source, counterpart, identifiers in ((left, right, left_only), (right, left, right_only)):
            unmatched.extend(
                {"source": source, "counterpart_source": counterpart, "facility_id": ccn}
                for ccn in sorted(identifiers)
            )
    return summary, unmatched


def _period_index(pairs):
    dates = {}
    years = defaultdict(set)
    for profile, row in pairs:
        dates[(row.facility_id, row.start, row.end)] = (profile, row)
        years[row.facility_id].add(row.end.year)
    return dates, years


def _compare_periods(observations, other_rows, other_ids, measure, counterpart):
    other_dates, other_years = _period_index(other_rows)
    for profile, row in observations:
        years = other_years.get(row.facility_id, ())
        matched = other_dates.get((row.facility_id, row.start, row.end))
        score_status = row.values.get("score_status")
        if matched:
            decision = "exact_window"
            if counterpart == QUALITY_SOURCE:
                score_status = matched[1].values["score_status"]
        elif row.facility_id not in other_ids:
            decision = "identifier_unmatched"
        elif not years:
            decision = "no_usable_counterpart_period"
        elif row.end.year not in years:
            decision = "year_mismatch"
        else:
            decision = "same_end_year_different_window"
        yield {
            "source": profile.dataset.source,
            "counterpart_source": counterpart,
            "input_key": profile.dataset.key,
            "source_record_number": row.number,
            "facility_id": row.facility_id,
            "measure_id": measure,
            "period_start": row.start,
            "period_end": row.end,
            "end_year": row.end.year,
            "counterpart_usable_end_years": "|".join(map(str, sorted(years))),
            "decision": decision,
            "quality_score_status": score_status,
            "matched_input_key": matched[0].dataset.key if matched else "",
            "matched_record_number": matched[1].number if matched else "",
        }


def period_alignment(profiles: list[Profile]) -> tuple[list[dict], list[dict]]:
    cost, quality = [], defaultdict(list)
    observed_cost, observed_quality = set(), set()
    for profile in profiles:
        source = profile.dataset.source
        for row in profile.records:
            if source == FINANCIAL_SOURCE:
                if row.facility_id:
                    observed_cost.add(row.facility_id)
                if row.status == "usable":
                    cost.append((profile, row))
            elif source == QUALITY_SOURCE:
                if row.facility_id:
                    observed_quality.add(row.facility_id)
                if row.status == "usable" and row.values["measure_id"] in QUALITY_UNITS:
                    quality[row.values["measure_id"]].append((profile, row))

    details = []
    for measure in QUALITY_UNITS:
        observations = quality[measure]
        details.extend(_compare_periods(cost, observations, observed_quality, measure, QUALITY_SOURCE))
        details.extend(_compare_periods(observations, cost, observed_cost, measure, FINANCIAL_SOURCE))

    counts = Counter()
    distinct_facilities = defaultdict(set)
    with_score = Counter()
    for row in details:
        key = row["source"], row["counterpart_source"], row["measure_id"], row["end_year"], row["decision"]
        counts[key] += 1
        distinct_facilities[key].add(row["facility_id"])
        if row["decision"] == "exact_window" and row["quality_score_status"] == "reported_numeric":
            with_score[key] += 1
    summary = [
        {
            "source": key[0], "counterpart_source": key[1], "measure_id": key[2],
            "end_year": key[3], "decision": key[4], "periods": counts[key],
            "facilities": len(distinct_facilities[key]), "exact_windows_with_numeric_score": with_score[key],
        }
        for key in sorted(counts)
    ]
    return summary, details
