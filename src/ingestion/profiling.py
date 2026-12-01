"""Parse CMS records as text first and profile data quality before matching."""

import csv
import hashlib
import io
import json
import re
from collections import Counter
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from zipfile import BadZipFile, ZipFile

from .artifacts import Artifact, IngestionError
from .inspect_csv import read_header, read_records
from .schema import (
    MISSING,
    NONNEGATIVE_COST,
    QUALITY_UNITS,
    as_date,
    as_number,
    field_type,
    normalize_ccn,
    normalize_measure_id,
    schema_for,
)
from .sources import Dataset

FINANCIAL_SOURCE = "cost_report"
REFERENCE_SOURCE = "hospital_reference"
QUALITY_SOURCE = "hospital_quality"
ANNUAL_DAY_RANGE = range(350, 381)


@dataclass(slots=True)
class Record:
    number: int
    values: dict
    fingerprint: str
    status: str = "usable"
    start: date | None = None
    end: date | None = None

    @property
    def facility_id(self) -> str:
        return self.values["facility_id"]

    @property
    def period_days(self) -> int | None:
        if self.start is None or self.end is None or self.end < self.start:
            return None
        return (self.end - self.start).days + 1


@dataclass
class Profile:
    dataset: Dataset
    artifact: Artifact
    columns: list[str] = field(default_factory=list)
    mapping: dict[str, str] = field(default_factory=dict)
    types: dict[str, str] = field(default_factory=dict)
    records: list[Record] = field(default_factory=list)
    nulls: Counter = field(default_factory=Counter)
    issues: list[dict] = field(default_factory=list)
    duplicate_groups: Counter = field(default_factory=Counter)

    def issue(self, record: Record, issue: str, column: str = "", value="") -> None:
        self.issues.append({
            "input_key": self.dataset.key,
            "source_record_number": record.number,
            "facility_id": record.facility_id,
            "issue": issue,
            "column": column,
            "value": value,
        })


@contextmanager
def open_source_csv(data_dir, dataset: Dataset, artifact: Artifact):
    """Yield the original header and raw logical CSV records, including blanks."""
    try:
        with ExitStack() as stack:
            handle = stack.enter_context(artifact.open(data_dir))
            if dataset.archive_member:
                archive = stack.enter_context(ZipFile(handle))
                handle = stack.enter_context(archive.open(dataset.archive_member))
            stream = stack.enter_context(io.TextIOWrapper(handle, encoding="utf-8-sig", newline=""))
            reader = csv.reader(stream, strict=True)
            columns = read_header(reader)
            yield columns, read_records(reader, columns)
    except (IngestionError, BadZipFile, OSError, ValueError, csv.Error, KeyError) as error:
        member = f" (ZIP member {dataset.archive_member})" if dataset.archive_member else ""
        raise IngestionError(f"{dataset.key} at {artifact.resolved_url}{member}: {error}") from error


def profile_csv(
    data_dir, dataset: Dataset, artifact: Artifact, extra_fields: dict[str, str] | None = None,
) -> Profile:
    profile = Profile(dataset, artifact)
    with open_source_csv(data_dir, dataset, artifact) as (columns, rows):
        profile.columns = columns
        _profile_records(profile, rows, extra_fields)
    return profile


def _profile_records(profile: Profile, rows, extra_fields) -> None:
    source = profile.dataset.source
    profile.mapping = schema_for(source, profile.columns, extra_fields)
    profile.types = {
        name: field_type(source, name, profile.mapping.get(name, ""))
        for name in profile.columns
    }
    identifier = next(name for name, alias in profile.mapping.items() if alias == "facility_id")
    fields = [
        (index, name, profile.mapping.get(name), profile.types[name])
        for index, name in enumerate(profile.columns)
    ]
    # Match exact values by normalized header name even if releases reorder columns.
    ordered_fields = sorted(fields, key=lambda entry: entry[1].strip().casefold())
    fingerprint_prefix = _fingerprint([entry[1].strip().casefold() for entry in ordered_fields])
    for number, row in rows:
        signature = fingerprint_prefix.copy()
        signature.update(_row_bytes([row[entry[0]] for entry in ordered_fields]))
        trimmed = [value.strip() for value in row]
        projected = {alias: trimmed[index] for index, _, alias, _ in fields if alias}
        raw_id = projected["facility_id"]
        projected["facility_id"] = normalize_ccn(raw_id)
        record = Record(number, projected, signature.hexdigest())
        if not record.facility_id:
            record.status = "invalid_identifier"
            profile.issue(record, record.status, identifier, raw_id)
        for index, header, alias, kind in fields:
            value = trimmed[index]
            is_missing = value.casefold() in MISSING
            if is_missing:
                profile.nulls[header] += 1
            if kind in {"nullable decimal", "nullable integer"}:
                parsed = None if is_missing else _numeric(profile, record, header, value, kind)
                if alias:
                    projected[alias] = parsed

        if source == FINANCIAL_SOURCE:
            _cost_record(profile, record)
        elif source == QUALITY_SOURCE:
            _quality_record(profile, record)
        profile.records.append(record)
    if not profile.records:
        raise IngestionError("CSV has headers but contains no records")


def _row_bytes(values: list[str]) -> bytes:
    return json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _fingerprint(values: list[str]):
    return hashlib.sha256(_row_bytes(values))


def _numeric(profile: Profile, record: Record, header: str, value: str, kind: str):
    number = as_number(value)
    if number is None or (kind == "nullable integer" and number != number.to_integral_value()):
        profile.issue(record, "invalid_numeric", header, value)
        return None
    if header.strip().casefold() == "hospital overall rating" and not 1 <= number <= 5:
        profile.issue(record, "numeric_out_of_range", header, value)
        return None
    if header.strip().casefold() == "sample" and number < 0:
        profile.issue(record, "numeric_out_of_range", header, value)
        return None
    return int(number) if kind == "nullable integer" else number


def _set_period(profile: Profile, record: Record, start_key: str, end_key: str) -> None:
    dates = []
    for name in (start_key, end_key):
        raw = record.values[name]
        result = as_date(raw)
        if result is None and raw.casefold() not in MISSING:
            profile.issue(record, "invalid_date", name, raw)
        record.values[name] = result
        dates.append(result)
    record.start, record.end = dates
    if record.period_days is None:
        issue = "missing_or_invalid_period" if None in dates else "reversed_period"
        profile.issue(record, issue)
        if record.status == "usable":
            record.status = issue


def _cost_record(profile: Profile, record: Record) -> None:
    values = record.values
    _set_period(profile, record, "fiscal_start", "fiscal_end")
    if values["report_record_number"].casefold() in MISSING:
        profile.issue(record, "missing_report_record_number", "rpt_rec_num")
        if record.status == "usable":
            record.status = "missing_report_record_number"
    if record.period_days is not None:
        if record.period_days not in ANNUAL_DAY_RANGE:
            profile.issue(record, "unusual_fiscal_duration", "period_days", record.period_days)
        if record.end.year != profile.dataset.catalog_year:
            profile.issue(record, "fiscal_end_year_differs_from_catalog", "fiscal_end", record.end)
    for name in sorted(NONNEGATIVE_COST):
        value = values[name]
        if value is not None and value < 0:
            profile.issue(record, "numeric_out_of_range", name, value)
            values[name] = None
    days, bed_days = values["inpatient_days"], values["available_bed_days"]
    if days is not None and bed_days is not None and days > bed_days:
        profile.issue(record, "inpatient_days_exceed_available_bed_days", "inpatient_days", days)


def _quality_record(profile: Profile, record: Record) -> None:
    values = record.values
    _set_period(profile, record, "window_start", "window_end")
    raw_measure = values["measure_id"]
    measure = normalize_measure_id(raw_measure) if raw_measure.casefold() not in MISSING else ""
    if not measure:
        profile.issue(record, "missing_measure_id", "Measure ID", raw_measure)
        if record.status == "usable":
            record.status = "missing_measure_id"
    raw_score = values["score"]
    token = raw_score.casefold()
    number = as_number(raw_score)
    units = QUALITY_UNITS.get(measure, "")
    footnotes = set(re.findall(r"(?<![0-9])[0-9]+(?![0-9])", values["footnote"]))
    suppression_footnote = bool(footnotes & {"1", "4"})
    if token in {"suppressed", "data suppressed", "too few to report"} or (
        token in MISSING and suppression_footnote
    ):
        status = "suppressed"
    elif token in MISSING:
        status = "not_applicable" if token == "not applicable" or "7" in footnotes else "unavailable"
    elif units and (number is None or number < 0 or (units == "fraction" and number > 100)):
        status = "invalid"
        issue = "invalid_numeric" if number is None else "numeric_out_of_range"
        profile.issue(record, issue, "Score", raw_score)
    else:
        status = "reported_numeric" if number is not None else "reported_text"

    values.update({
        "measure_id": measure,
        "measure_id_raw": raw_measure,
        "score": None,
        "score_raw": raw_score,
        "score_unit": units,
        "score_status": status,
        "suppression_footnote": suppression_footnote,
    })
    if status == "reported_numeric" and units:
        values["score"] = number / Decimal(100) if units == "fraction" else number
    if units and record.period_days is not None and record.period_days not in ANNUAL_DAY_RANGE:
        profile.issue(record, "unusual_selected_measure_duration", "period_days", record.period_days)
