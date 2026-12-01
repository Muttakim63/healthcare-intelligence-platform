"""Synthetic unit fixtures for CMS ingestion. Every fake HTTP response stays local."""

import csv
import gzip
import hashlib
import io
import json
from collections import Counter
from datetime import date
from decimal import Decimal
from email.message import Message
from pathlib import Path
from urllib.error import HTTPError
from zipfile import ZipFile

import pytest

from src.ingestion import artifacts
from src.ingestion.artifacts import CmsDownloader, IngestionError
from src.ingestion.cms import acquire, replay
from src.ingestion.profiling import profile_csv
from src.ingestion.reconcile import flag_outliers
from src.ingestion.schema import COST_FIELDS, QUALITY_FIELDS, REFERENCE_FIELDS
from src.ingestion.sources import CARE_ARCHIVE_CATALOG, CARE_DICTIONARY, CARE_METADATA, COST_CATALOG, COST_PAGE, cost_datasets

FIXTURE_SITE = "https://data.cms.gov/synthetic-unit-test/"
TEST_PDF = f"{FIXTURE_SITE}dictionary.pdf"


class SyntheticResponse(io.BytesIO):
    def __init__(self, url, body, size=None, content_type="application/octet-stream"):
        super().__init__(body)
        self.url = url
        self.headers = Message()
        self.headers["Content-Length"] = str(len(body) if size is None else size)
        self.headers["Content-Type"] = content_type

    def geturl(self):
        return self.url


def _csv(columns, rows):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(columns)
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


def _cost(ccn, report, start="01/01/2024", end="12/31/2024", revenue="100"):
    return [ccn, report, "SYNTHETIC HOSPITAL", "ZZ", start, end, revenue, "90", "10", "1", "2", "5", "1"]


def _quality(ccn, measure="OP_22", score="0", sample="10", footnote="", year=2024):
    return [ccn, measure, "SYNTHETIC MEASURE", score, sample, footnote, f"01/01/{year}", f"12/31/{year}"]


def _cost_metadata(year):
    return {
        "landingPage": {"accessURL": COST_PAGE},
        "title": f"Synthetic fiscal {year}",
        "temporal": [{"startDate": f"{year}-01-01", "endDate": f"{year}-12-31"}],
        "describedBy": {"downloadURL": TEST_PDF},
        "distribution": [{
            "downloadURL": f"{FIXTURE_SITE}cost-{year}.csv", "mediaType": "text/csv",
            "resourcesAPI": f"{FIXTURE_SITE}00000000-0000-0000-0000-{year:012}",
            "modified": "2026-01-01",
        }],
    }


def _care_metadata(identifier):
    return {
        "identifier": identifier, "released": "2026-05-01", "modified": "2026-04-20",
        "distribution": [{
            "downloadURL": f"{FIXTURE_SITE}{identifier}.csv", "mediaType": "text/csv", "describedBy": TEST_PDF,
        }],
    }


def _read_csv(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


@pytest.fixture
def synthetic_cms(monkeypatch):
    """Mock source metadata, CSVs and PDF bytes explicitly authored for unit tests."""
    synthetic_files = {
        COST_CATALOG: json.dumps({"dataset": [_cost_metadata(2023), _cost_metadata(2024)]}).encode(),
        f"{CARE_METADATA}/xubh-q36u": json.dumps(_care_metadata("xubh-q36u")).encode(),
        f"{CARE_METADATA}/yv7e-xc69": json.dumps(_care_metadata("yv7e-xc69")).encode(),
        TEST_PDF: b"%PDF-1.7\nSynthetic unit fixture, contents intentionally incomplete.",
        f"{FIXTURE_SITE}cost-2023.csv": _csv(COST_FIELDS, [
            _cost("000101", "1"),
            _cost("000909", "9", "01/01/2023", "12/31/2023"),
        ]),
        f"{FIXTURE_SITE}cost-2024.csv": _csv(COST_FIELDS, [
            _cost("000101", "1"),
            _cost("000202", "2", start="02/01/2024"),
            _cost("000303", "3", revenue="not-money"),
            _cost("000404", "4"),
            _cost("000404", "5"),
            _cost("000505", "6", "09/01/2023", "08/31/2024"),
            _cost("000505", "7", start="07/01/2024"),
            _cost("0101", "8"),
            _cost("01z555", "10"),
        ]),
        f"{FIXTURE_SITE}xubh-q36u.csv": _csv(REFERENCE_FIELDS, [
            ["000101", "SYNTHETIC A", "EXAMPLE CITY", "ZZ", "Acute", "Public", "Yes", "4"],
            ["000202", "SYNTHETIC B", "EXAMPLE CITY", "ZZ", "Acute", "Public", "Yes", "Not Available"],
            ["000202", "SYNTHETIC B CONFLICT", "EXAMPLE CITY", "ZZ", "Acute", "Public", "Yes", "3"],
        ]),
        f"{FIXTURE_SITE}yv7e-xc69.csv": _csv(QUALITY_FIELDS, [
            _quality("000101"),
            _quality("000101", "OP-18b", "120", year=2025),
            _quality("000202", score="Not Available", sample="Not Available", footnote="1, 3"),
            _quality("000404", score="10"),
            _quality("000707", score="999"),
            _quality("000707", measure="EDV", score="very high", sample="Not Applicable"),
            _quality("01Z555", score="25", footnote="4"),
            _quality("01Z555", measure="TEST", score="Not Applicable", footnote="7"),
        ]),
    }

    class SyntheticOpener:
        def open(self, request, timeout):
            assert timeout > 0
            return SyntheticResponse(request.full_url, synthetic_files[request.full_url])

    monkeypatch.setattr(artifacts, "build_opener", lambda *args: SyntheticOpener())
    return synthetic_files


def test_synthetic_catalog_resolves_configurable_years_and_rejects_gaps():
    catalog = {"dataset": [_cost_metadata(2024), _cost_metadata(2023)]}
    found = cost_datasets(catalog, 2023, 2024)
    assert [item.catalog_year for item in found] == [2023, 2024]
    assert found[1].source_version == "00000000-0000-0000-0000-000000002024"
    with pytest.raises(IngestionError, match="Available years: 2023, 2024"):
        cost_datasets(catalog, 2022, 2024)


def test_synthetic_download_retries_incomplete_and_verifies_original_bytes(tmp_path, monkeypatch):
    body = b"Facility ID\n000101\n"
    url = f"{FIXTURE_SITE}retry.csv"
    failures = [
        HTTPError(url, 503, "Synthetic transient HTTP response", None, None),
        SyntheticResponse(url, body[:3], size=len(body)),
        SyntheticResponse(url, body),
    ]
    sleeps = []
    monkeypatch.setattr(artifacts.time, "sleep", sleeps.append)
    downloader = CmsDownloader(tmp_path, 10, 2)

    def open_fixture(request, timeout):
        result = failures.pop(0)
        if isinstance(result, HTTPError):
            raise result
        return result

    monkeypatch.setattr(downloader.opener, "open", open_fixture)
    artifact = downloader.fetch(url, "csv")
    assert sleeps == [1, 2]
    assert artifact.sha256 == hashlib.sha256(body).hexdigest()
    assert gzip.decompress((tmp_path / artifact.path).read_bytes()) == body
    artifact.verify(tmp_path)
    (tmp_path / artifact.path).write_bytes(gzip.compress(b"tampered"))
    with pytest.raises(IngestionError, match="checksum or byte count mismatch"):
        artifact.verify(tmp_path)


def test_synthetic_snapshot_produces_audit_and_exact_offline_replay(tmp_path, synthetic_cms, monkeypatch):
    manifest_path, reports = acquire(tmp_path, 2023, 2024, 10, 0, 10)
    manifest = json.loads(manifest_path.read_text())
    assert manifest["status"] == "complete"
    assert [item["record_count"] for item in manifest["inputs"]] == [2, 9, 3, 8]
    assert len(manifest["artifacts"]) == 8
    assert manifest["inputs"][3]["reporting_period"]["end_years"] == [2024, 2025]

    duplicates = _read_csv(reports / "duplicate_groups.csv")
    assert Counter(row["decision"] for row in duplicates)["quarantine_conflicting_values"] == 4
    assert {"multiple_periods_in_fiscal_end_year", "overlapping_fiscal_period"} <= {
        row["group_type"] for row in duplicates
    }
    exact = [row for row in duplicates if row["decision"] == "keep_identical_representative"]
    assert [row["input_key"] for row in exact] == ["cost_report:2024"]

    observations = _read_csv(reports / "period_alignment.csv.gz")
    decisions = {(row["source"], row["facility_id"], row["measure_id"]): row["decision"] for row in observations}
    assert decisions[("cost_report", "000101", "OP_22")] == "exact_window"
    assert decisions[("cost_report", "000101", "OP_18B")] == "year_mismatch"
    assert decisions[("cost_report", "000202", "OP_22")] == "same_end_year_different_window"
    assert decisions[("hospital_quality", "000404", "OP_22")] == "no_usable_counterpart_period"
    assert decisions[("hospital_quality", "000707", "OP_22")] == "identifier_unmatched"
    unmatched = _read_csv(reports / "unmatched_hospitals.csv")
    assert {"source": "hospital_quality", "counterpart_source": "cost_report", "facility_id": "000707"} in unmatched

    quality = _read_csv(reports / "samples" / "hospital_quality.csv")
    scores = {(row["facility_id"], row["measure_id"]): row for row in quality}
    assert scores[("000101", "OP_22")]["score"] == "0"
    assert scores[("000101", "OP_18B")]["score_unit"] == "minutes"
    assert scores[("000202", "OP_22")]["score_status"] == "suppressed"
    assert scores[("01Z555", "OP_22")]["score"] == "0.25"
    assert scores[("01Z555", "OP_22")]["suppression_footnote"] == "True"
    issues = _read_csv(reports / "validation_issues.csv")
    assert {"invalid_numeric", "invalid_identifier", "unusual_fiscal_duration", "numeric_out_of_range"} <= {
        issue["issue"] for issue in issues
    }

    def prohibit_network(*args, **kwargs):
        pytest.fail("Offline snapshot replay attempted to create a downloader")

    monkeypatch.setattr(artifacts, "build_opener", prohibit_network)
    replay_manifest, replay_reports = replay(tmp_path, manifest_path)
    assert json.loads(replay_manifest.read_text())["source_manifest"] == manifest["run_id"]
    for file in Path(reports).rglob("*"):
        if file.is_file():
            assert file.read_bytes() == (replay_reports / file.relative_to(reports)).read_bytes()


def test_synthetic_malformed_delivery_produces_failed_manifest(tmp_path, synthetic_cms):
    synthetic_cms[f"{FIXTURE_SITE}cost-2024.csv"] = b"Unexpected\nHeader\n"
    with pytest.raises(IngestionError, match="Missing required CSV headers"):
        acquire(tmp_path, 2024, 2024, 10, 0, 10)
    manifests = list((tmp_path / "raw" / "manifests").glob("*.json"))
    assert len(manifests) == 1
    assert json.loads(manifests[0].read_text())["status"] == "failed"
    assert not (tmp_path / "processed").exists()


def test_synthetic_archive_uses_both_members_and_refuses_partial_refresh(tmp_path, synthetic_cms):
    archive_url = f"{FIXTURE_SITE}archive.zip"
    synthetic_cms[CARE_ARCHIVE_CATALOG] = json.dumps({"data": [{
        "theme": "hospitals", "type": "theme", "date": "2025-01-01", "url": "/synthetic-unit-test/archive.zip",
    }]}).encode()
    synthetic_cms[CARE_DICTIONARY] = synthetic_cms[TEST_PDF]
    with io.BytesIO() as stream:
        with ZipFile(stream, "w") as archive:
            archive.writestr("Nested/HOSPITAL_GENERAL_INFORMATION.CSV", synthetic_cms[f"{FIXTURE_SITE}xubh-q36u.csv"])
            archive.writestr("Timely_and_Effective_Care-Hospital.csv", synthetic_cms[f"{FIXTURE_SITE}yv7e-xc69.csv"])
        synthetic_cms[archive_url] = stream.getvalue()

    manifest_path, reports = acquire(tmp_path, 2024, 2024, 10, 0, 10, archive_release="2025-01-01")
    manifest = json.loads(manifest_path.read_text())
    reference, quality = manifest["inputs"][1:]
    assert reference["record_count"] == 3
    assert quality["record_count"] == 8
    assert reference["artifact_sha256"] == quality["artifact_sha256"]
    assert reference["dataset"]["archive_member"] == "Nested/HOSPITAL_GENERAL_INFORMATION.CSV"
    assert quality["dataset"]["publication_date"] == "2025-01-01"
    _, replay_reports = replay(tmp_path, manifest_path)
    assert (reports / "source_coverage.csv").read_bytes() == (replay_reports / "source_coverage.csv").read_bytes()

    with io.BytesIO() as stream:
        with ZipFile(stream, "w") as archive:
            archive.writestr("Hospital_General_Information.csv", synthetic_cms[f"{FIXTURE_SITE}xubh-q36u.csv"])
        synthetic_cms[archive_url] = stream.getvalue()
    with pytest.raises(IngestionError, match="Choose a published archive date that includes both requested files"):
        acquire(tmp_path, 2024, 2024, 10, 0, 10, archive_release="2025-01-01")


def test_synthetic_outlier_keeps_reported_value(tmp_path, synthetic_cms):
    url = f"{FIXTURE_SITE}cost-2024.csv"
    synthetic_cms[url] = _csv(COST_FIELDS, [
        _cost(f"{index:06}", str(index), revenue=str(index if index <= 20 else 99_999))
        for index in range(1, 22)
    ])
    artifact = CmsDownloader(tmp_path, 10, 0).fetch(url, "csv")
    dataset = cost_datasets({"dataset": [_cost_metadata(2024)]}, 2024, 2024)[0]
    profile = profile_csv(tmp_path, dataset, artifact)
    bounds = flag_outliers([profile])
    revenue = next(item for item in bounds if item["field"] == "net_patient_revenue")
    assert revenue["flagged"] == 1
    assert profile.records[-1].end == date(2024, 12, 31)
    assert profile.records[-1].values["net_patient_revenue"] == Decimal("99999")
