"""Emit coverage, reconciliation, data dictionaries and cleaned CSV previews."""

import csv
import gzip
import io
import json
from collections import Counter, defaultdict
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from .alignment import period_alignment, provider_alignment
from .profiling import FINANCIAL_SOURCE, QUALITY_SOURCE, REFERENCE_SOURCE, Profile
from .reconcile import flag_outliers, reconcile
from .schema import FIELDS, QUALITY_UNITS

ISSUE_FIELDS = "input_key source_record_number facility_id issue column value"
DUPLICATE_FIELDS = (
    "group_type group_key group_rows variants input_key source_record_number facility_id "
    "report_record_number measure_id period_start period_end decision"
)
ALIGNMENT_FIELDS = (
    "source counterpart_source input_key source_record_number facility_id measure_id period_start "
    "period_end end_year counterpart_usable_end_years decision quality_score_status "
    "matched_input_key matched_record_number"
)
SCORE_STATUSES = ("reported_numeric", "reported_text", "suppressed", "unavailable", "not_applicable", "invalid")


def write_csv(path: Path, columns: str | list[str], rows) -> None:
    with ExitStack() as stack:
        file = stack.enter_context(path.open("wb"))
        if path.suffix == ".gz":
            file = stack.enter_context(gzip.GzipFile(filename="", fileobj=file, mode="wb", mtime=0))
        stream = stack.enter_context(io.TextIOWrapper(file, encoding="utf-8", newline=""))
        writer = csv.DictWriter(
            stream, fieldnames=columns.split() if isinstance(columns, str) else columns, lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)


def write_json(path: Path, payload) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, indent=2, sort_keys=True, ensure_ascii=False)
        stream.write("\n")


def reporting_period(profile: Profile) -> dict:
    dataset = profile.dataset
    if dataset.source == REFERENCE_SOURCE:
        return {"basis": "roster_as_of", "as_of_date": dataset.publication_date}
    dated = [row for row in profile.records if row.period_days is not None]
    return {
        "basis": "fiscal_report" if dataset.source == FINANCIAL_SOURCE else "measure_window",
        "earliest_start": min(row.start.isoformat() for row in dated) if dated else None,
        "latest_end": max(row.end.isoformat() for row in dated) if dated else None,
        "end_years": sorted({row.end.year for row in dated}),
        "valid_period_records": len(dated),
        "undated_or_invalid_records": len(profile.records) - len(dated),
    }


def _coverage(profiles: list[Profile]):
    for profile in profiles:
        dataset = profile.dataset
        cohorts = defaultdict(list)
        for row in profile.records:
            period = str(row.end.year) if row.period_days is not None else "unknown"
            cohorts["roster_snapshot" if dataset.source == REFERENCE_SOURCE else period].append(row)
        for cohort, rows in sorted(cohorts.items()):
            dated = [row for row in rows if row.period_days is not None]
            yield {
                "source": dataset.source,
                "input_key": dataset.key,
                "source_version": dataset.source_version,
                "publication_date": dataset.publication_date,
                "source_modified": dataset.source_modified,
                "catalog_year": dataset.catalog_year,
                "actual_end_year_or_snapshot": cohort,
                "records": len(rows),
                "distinct_valid_ids": len({row.facility_id for row in rows if row.facility_id}),
                "invalid_identifier_rows": sum(not row.facility_id for row in rows),
                "usable_key_records": sum(row.status == "usable" for row in rows),
                "earliest_period_start": min((row.start for row in dated), default=None),
                "latest_period_end": max((row.end for row in dated), default=None),
            }


def _quality_coverage(profiles: list[Profile]):
    for profile in profiles:
        if profile.dataset.source != QUALITY_SOURCE:
            continue
        groups = defaultdict(Counter)
        for row in profile.records:
            values = row.values
            key = (values["measure_id"], str(row.start or ""), str(row.end or ""))
            counts = groups[key]
            counts["records"] += 1
            counts[values["score_status"]] += 1
            counts["suppression_footnote_rows"] += values["suppression_footnote"]
            counts["usable_key_records"] += row.status == "usable"
        for (measure, start, end), counts in sorted(groups.items()):
            yield {
                "input_key": profile.dataset.key, "measure_id": measure, "window_start": start, "window_end": end,
                **counts,
                **{status: counts[status] for status in SCORE_STATUSES},
            }


def _dictionary(profiles: list[Profile]):
    for profile in profiles:
        for column in profile.columns:
            yield {
                "input_key": profile.dataset.key,
                "source_header": column,
                "validation_type": profile.types[column],
                "cleaned_column": profile.mapping.get(column),
                "official_dictionary_url": profile.dataset.data_dictionary_url,
            }


def _validation(profiles: list[Profile]) -> dict:
    return {
        profile.dataset.key: {
            "record_count": len(profile.records),
            "status_counts": Counter(row.status for row in profile.records),
            "null_counts_by_raw_column": {column: profile.nulls[column] for column in profile.columns},
            "issues_by_type": Counter(issue["issue"] for issue in profile.issues),
            "invalid_numeric_by_column": Counter(
                issue["column"] for issue in profile.issues if issue["issue"] == "invalid_numeric"
            ),
            "duplicate_groups_by_type": profile.duplicate_groups,
            "reporting_period": reporting_period(profile),
        }
        for profile in profiles
    }


def _samples(path: Path, profiles: list[Profile], sample_rows: int) -> None:
    path.mkdir()
    for profile in profiles:
        dataset = profile.dataset
        source = dataset.source
        columns = list(FIELDS[source].values())
        prefix = ["input_key", "source_record_number", "artifact_sha256"]
        if source == FINANCIAL_SOURCE:
            columns += ["period_days"]
        elif source == REFERENCE_SOURCE:
            columns += ["snapshot_date"]
        else:
            columns += ["measure_id_raw", "score_raw", "score_unit", "score_status", "suppression_footnote", "period_days"]
        rows = []
        for row in profile.records:
            if row.status != "usable" or (
                source == QUALITY_SOURCE and row.values["measure_id"] not in QUALITY_UNITS
            ):
                continue
            sample = {
                "input_key": dataset.key, "source_record_number": row.number, "artifact_sha256": profile.artifact.sha256,
                **{column: row.values.get(column) for column in columns},
            }
            if "period_days" in columns:
                sample["period_days"] = row.period_days
            if source == REFERENCE_SOURCE:
                sample["snapshot_date"] = dataset.publication_date
            rows.append(sample)
            if len(rows) == sample_rows:
                break
        filename = f"{source}_{dataset.catalog_year}.csv" if dataset.catalog_year else f"{source}.csv"
        write_csv(path / filename, prefix + columns, rows)


def publish_reports(
    data_dir: Path, run_id: str, profiles: list[Profile], start_year: int, end_year: int, sample_rows: int,
) -> Path:
    duplicates = reconcile(profiles, start_year, end_year)
    outliers = flag_outliers(profiles)
    provider_summary, unmatched = provider_alignment(profiles)
    alignment_summary, detail = period_alignment(profiles)

    processed = data_dir / "processed"
    processed.mkdir(parents=True, exist_ok=True)
    destination = processed / run_id
    with TemporaryDirectory(dir=processed, prefix=".reports-") as scratch:
        path = Path(scratch) / "reports"
        path.mkdir()
        write_json(path / "validation.json", _validation(profiles))
        write_csv(path / "validation_issues.csv", ISSUE_FIELDS, (issue for p in profiles for issue in p.issues))
        write_csv(path / "duplicate_groups.csv", DUPLICATE_FIELDS, duplicates)
        write_csv(path / "outlier_bounds.csv",
                  "source cohort field numeric_values lower_bound upper_bound flagged screen_status", outliers)
        write_csv(path / "source_coverage.csv",
                  "source input_key source_version publication_date source_modified catalog_year actual_end_year_or_snapshot "
                  "records distinct_valid_ids invalid_identifier_rows usable_key_records earliest_period_start latest_period_end",
                  _coverage(profiles))
        write_csv(path / "quality_measure_coverage.csv",
                  "input_key measure_id window_start window_end records suppression_footnote_rows usable_key_records "
                  + " ".join(SCORE_STATUSES), _quality_coverage(profiles))
        write_csv(path / "provider_join_summary.csv",
                  "left_source right_source left_valid_ids right_valid_ids shared_ids left_only_ids right_only_ids "
                  "shared_ids_with_usable_rows temporal_rule", provider_summary)
        write_csv(path / "unmatched_hospitals.csv", "source counterpart_source facility_id", unmatched)
        write_csv(path / "join_feasibility.csv",
                  "source counterpart_source measure_id end_year decision periods facilities exact_windows_with_numeric_score",
                  alignment_summary)
        write_csv(path / "period_alignment.csv.gz", ALIGNMENT_FIELDS, detail)
        write_csv(path / "data_dictionary.csv",
                  "input_key source_header validation_type cleaned_column official_dictionary_url", _dictionary(profiles))
        _samples(path / "samples", profiles, sample_rows)
        path.rename(destination)
    return destination.relative_to(data_dir)
