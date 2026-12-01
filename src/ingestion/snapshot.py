"""Read and verify the file snapshot contract shared by replay and PostgreSQL."""

from dataclasses import dataclass, fields
from pathlib import Path

from .artifacts import Artifact, IngestionError
from .profiling import FINANCIAL_SOURCE, QUALITY_SOURCE, REFERENCE_SOURCE, Profile, profile_csv
from .reports import reporting_period
from .sources import Dataset

MANIFEST_SCHEMA = 1


@dataclass(frozen=True)
class SnapshotInput:
    dataset: Dataset
    artifact: Artifact
    dictionary_sha256: str
    record_count: int
    reporting_period: dict


def verify_manifest(data_dir: Path, manifest: dict) -> list[SnapshotInput]:
    try:
        if manifest["schema_version"] != MANIFEST_SCHEMA or manifest["status"] != "complete":
            raise IngestionError("A complete manifest with a supported schema version is required")
        start_year, end_year = manifest["requested_catalog_years"]
        if not 1900 <= start_year <= end_year <= 9999 or manifest["sample_rows"] < 1:
            raise IngestionError("Invalid fiscal year range or sample size in manifest")
        inputs = [(Dataset(**item["dataset"]), item) for item in manifest["inputs"]]
        expected = [(FINANCIAL_SOURCE, year) for year in range(start_year, end_year + 1)]
        expected += [(REFERENCE_SOURCE, None), (QUALITY_SOURCE, None)]
        if [(dataset.source, dataset.catalog_year) for dataset, _ in inputs] != expected:
            raise IngestionError("Manifest inputs do not match the requested cost years and two Care Compare sources")

        artifacts = {}
        for item in manifest["artifacts"]:
            artifact = Artifact(**{field.name: item[field.name] for field in fields(Artifact)})
            if artifact.path.as_posix() != item["path"] or artifact.requested_url in artifacts:
                raise IngestionError(f"Unexpected artifact path or duplicate URL in manifest: {item['path']}")
            artifact.verify(data_dir)
            artifacts[artifact.requested_url] = artifact

        verified = []
        for dataset, item in inputs:
            artifact = artifacts[dataset.download_url]
            dictionary = artifacts[dataset.data_dictionary_url]
            if (dataset.key != item["input_key"] or artifact.sha256 != item["artifact_sha256"]
                    or dictionary.sha256 != item["dictionary_sha256"] or dictionary.format != "pdf"
                    or artifact.format != ("zip" if dataset.archive_member else "csv")):
                raise IngestionError(f"Manifest artifact mismatch for {dataset.key}")
            verified.append(SnapshotInput(
                dataset, artifact, dictionary.sha256, item["record_count"], item["reporting_period"],
            ))
        return verified
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise IngestionError(f"Invalid CMS snapshot manifest: {error}") from error


def profile_input(
    data_dir: Path, entry: SnapshotInput, extra_fields: dict[str, str] | None = None,
) -> Profile:
    profile = profile_csv(data_dir, entry.dataset, entry.artifact, extra_fields)
    if len(profile.records) != entry.record_count or reporting_period(profile) != entry.reporting_period:
        raise IngestionError(f"Record count or reporting periods changed for {entry.dataset.key}")
    return profile
