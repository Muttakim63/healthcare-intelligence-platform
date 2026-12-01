"""Acquire official CMS hospital files or replay an exact local snapshot."""

import argparse
import json
import logging
import math
import os
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from .artifacts import Artifact, CmsDownloader, IngestionError, utc_now
from .profiling import Profile, profile_csv
from .reports import publish_reports, reporting_period, write_json
from .snapshot import MANIFEST_SCHEMA, profile_input, verify_manifest
from .sources import discover

LOGGER = logging.getLogger(__name__)
DEFAULT_YEAR = 2024
DEFAULT_SAMPLE_ROWS = 50


def _run_id() -> str:
    return f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')}-{uuid4().hex[:8]}"


def _artifact_entry(artifact: Artifact) -> dict:
    return {
        **asdict(artifact),
        "path": artifact.path.as_posix(),
        "source_filename": artifact.source_filename,
        "storage_encoding": artifact.storage_encoding,
    }


def _write_manifest(path: Path, manifest: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
    try:
        write_json(temporary, manifest)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _record_failure(path: Path, manifest: dict, error) -> None:
    manifest.update(status="failed", completed_at_utc=utc_now(), error=str(error))
    try:
        _write_manifest(path, manifest)
    except OSError as save_error:
        LOGGER.error("Could not write failure manifest %s: %s", path, save_error)
    else:
        LOGGER.error("Failure manifest: %s", path)


def _finish(data_dir: Path, manifest: dict, profiles: list[Profile], path: Path) -> tuple[Path, Path]:
    start_year, end_year = manifest["requested_catalog_years"]
    reports = publish_reports(data_dir, manifest["run_id"], profiles, start_year, end_year, manifest["sample_rows"])
    manifest.update(status="complete", reports_path=reports.as_posix(), completed_at_utc=utc_now())
    _write_manifest(path, manifest)
    return path, data_dir / reports


def acquire(
    data_dir: Path, start_year: int, end_year: int, timeout: float, retries: int, sample_rows: int,
    archive_release: str | None = None,
) -> tuple[Path, Path]:
    run_id = _run_id()
    manifest = {
        "schema_version": MANIFEST_SCHEMA,
        "operation": "acquire",
        "run_id": run_id,
        "started_at_utc": utc_now(),
        "requested_catalog_years": [start_year, end_year],
        "requested_care_compare_archive": archive_release,
        "sample_rows": sample_rows,
        "artifacts": [],
        "inputs": [],
    }
    path = data_dir / "raw" / "manifests" / f"{run_id}.json"
    downloader = CmsDownloader(data_dir, timeout, retries)
    fetched: dict[str, Artifact] = {}

    def fetch(url: str, file_format: str) -> Artifact:
        if url not in fetched:
            LOGGER.info("Downloading %s", url)
            artifact = downloader.fetch(url, file_format)
            fetched[url] = artifact
            manifest["artifacts"].append(_artifact_entry(artifact))
        return fetched[url]

    try:
        datasets = discover(fetch, data_dir, start_year, end_year, archive_release)
        profiles = []
        for dataset in datasets:
            artifact = fetch(dataset.download_url, "zip" if dataset.archive_member else "csv")
            dictionary = fetch(dataset.data_dictionary_url, "pdf")
            profile = profile_csv(data_dir, dataset, artifact)
            profiles.append(profile)
            manifest["inputs"].append({
                "input_key": dataset.key,
                "dataset": asdict(dataset),
                "artifact_sha256": artifact.sha256,
                "dictionary_sha256": dictionary.sha256,
                "record_count": len(profile.records),
                "reporting_period": reporting_period(profile),
            })
            LOGGER.info("Parsed %s: %s records", dataset.key, len(profile.records))
        return _finish(data_dir, manifest, profiles, path)
    except (IngestionError, OSError) as error:
        _record_failure(path, manifest, error)
        raise


def replay(data_dir: Path, snapshot_path: Path) -> tuple[Path, Path]:
    try:
        template = json.loads(snapshot_path.read_text(encoding="utf-8"))
        entries = verify_manifest(data_dir, template)
        profiles = [profile_input(data_dir, entry) for entry in entries]
    except (IngestionError, ValueError) as error:
        raise IngestionError(f"Invalid manifest {snapshot_path}: {error}") from error

    manifest = dict(template)
    for field in ("reports_path", "completed_at_utc"):
        manifest.pop(field, None)
    manifest.update(
        operation="replay", source_manifest=template["run_id"], run_id=_run_id(), started_at_utc=utc_now(),
    )
    path = data_dir / "raw" / "manifests" / f"{manifest['run_id']}.json"
    return _finish(data_dir, manifest, profiles, path)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    fresh = commands.add_parser("acquire", help="Resolve and download official CMS files")
    fresh.add_argument("--start-year", type=int, default=DEFAULT_YEAR, help="First cost-report catalog year (default: 2024)")
    fresh.add_argument("--end-year", type=int, help="Last cost-report catalog year (defaults to start year)")
    fresh.add_argument("--care-compare-release", type=date.fromisoformat, metavar="YYYY-MM-DD",
                       help="CMS hospital archive date; omit to use the current Care Compare CSVs")
    fresh.add_argument("--timeout", type=float, default=45, help="HTTP connection and read timeout in seconds (default: 45)")
    fresh.add_argument("--retries", type=int, default=2, help="Retries after the first HTTP attempt (default: 2)")
    fresh.add_argument("--sample-rows", type=int, default=DEFAULT_SAMPLE_ROWS, help="Maximum cleaned rows per input (default: 50)")
    pinned = commands.add_parser("replay", help="Verify and reprocess a complete snapshot with no network requests")
    pinned.add_argument("--manifest", type=Path, required=True)
    for command in (fresh, pinned):
        command.add_argument("--data-dir", type=Path, default=Path("data"), help="Raw and processed output root (default: data)")
    return parser


def main() -> int:
    parser = _parser()
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        if args.command == "acquire":
            end_year = args.end_year if args.end_year is not None else args.start_year
            if not 1900 <= args.start_year <= end_year <= 9999:
                parser.error("Specify an ordered, inclusive cost-report year range")
            if args.retries < 0 or not math.isfinite(args.timeout) or args.timeout <= 0 or args.sample_rows <= 0:
                parser.error("Timeout and sample size must be positive and retries must be nonnegative")
            manifest, reports = acquire(
                args.data_dir, args.start_year, end_year, args.timeout, args.retries, args.sample_rows,
                archive_release=args.care_compare_release.isoformat() if args.care_compare_release else None,
            )
        else:
            manifest, reports = replay(args.data_dir, args.manifest)
    except (IngestionError, OSError) as error:
        LOGGER.error("%s", error)
        return 1
    print(f"Manifest: {manifest}")
    print(f"Reports:  {reports}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
