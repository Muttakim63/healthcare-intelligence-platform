"""Resolve CMS-published CSV distributions from official catalog metadata."""

import json
from dataclasses import dataclass
from datetime import date
from pathlib import PurePosixPath
from urllib.parse import urljoin, urlsplit
from uuid import UUID
from zipfile import BadZipFile, ZipFile

from .artifacts import IngestionError

COST_PAGE = "https://data.cms.gov/provider-compliance/cost-reports/hospital-provider-cost-report"
COST_SERIES_ID = "44060663-47d8-4ced-a115-b53b4c270acb"
COST_CATALOG = "https://data.cms.gov/data.json"
CARE_COMPARE = "https://data.cms.gov/provider-data"
CARE_METADATA = f"{CARE_COMPARE}/api/1/metastore/schemas/dataset/items"
CARE_ARCHIVE = f"{CARE_COMPARE}/archived-data/hospitals"
CARE_ARCHIVE_CATALOG = f"{CARE_COMPARE}/api/1/archive/aggregate/theme/hospitals/relative"
CARE_DICTIONARY = f"{CARE_COMPARE}/sites/default/files/data_dictionaries/hospital/HOSPITAL_Data_Dictionary.pdf"
REFERENCE_ID = "xubh-q36u"
QUALITY_ID = "yv7e-xc69"
CARE_SOURCES = (
    ("hospital_reference", REFERENCE_ID, "Hospital_General_Information.csv"),
    ("hospital_quality", QUALITY_ID, "Timely_and_Effective_Care-Hospital.csv"),
)


@dataclass(frozen=True)
class Dataset:
    source: str
    dataset_id: str
    source_page: str
    source_version: str
    publication_date: str | None
    source_modified: str | None
    download_url: str
    data_dictionary_url: str
    license_url: str | None
    catalog_year: int | None = None
    catalog_start: str | None = None
    catalog_end: str | None = None
    archive_member: str | None = None

    @property
    def key(self) -> str:
        return f"{self.source}:{self.catalog_year or self.source_version}"


def _csv_distribution(item: dict) -> dict:
    choices = [
        distribution for distribution in item["distribution"]
        if distribution.get("downloadURL") and distribution.get("mediaType") == "text/csv"
    ]
    if len(choices) != 1:
        raise IngestionError(f"Expected one published CSV for {item.get('title')!r}; found {len(choices)}")
    return choices[0]


def cost_datasets(catalog: dict, start_year: int, end_year: int) -> list[Dataset]:
    by_year = {}
    try:
        for item in catalog["dataset"]:
            landing_page = item.get("landingPage")
            if not isinstance(landing_page, dict) or landing_page.get("accessURL") != COST_PAGE:
                continue
            periods = item["temporal"]
            if len(periods) != 1:
                raise IngestionError(f"Ambiguous cost-report catalog period for {item['title']!r}")
            period = periods[0]
            start = date.fromisoformat(period["startDate"])
            end = date.fromisoformat(period["endDate"])
            if start != date(end.year, 1, 1) or end != date(end.year, 12, 31):
                raise IngestionError(f"Expected a calendar year label for {item['title']!r}")
            if end.year in by_year:
                raise IngestionError(f"CMS catalog has multiple cost-report entries for {end.year}")
            by_year[end.year] = (item, start, end)

        missing = sorted(set(range(start_year, end_year + 1)) - by_year.keys())
        if missing:
            available = ", ".join(map(str, sorted(by_year))) or "none"
            raise IngestionError(f"CMS has no cost-report distribution for {missing}. Available years: {available}")

        selected = []
        for year in range(start_year, end_year + 1):
            item, start, end = by_year[year]
            dist = _csv_distribution(item)
            # The current catalog item ID may be a movable series alias. The
            # CSV distribution's resource API identifies its actual version.
            version = str(UUID(urlsplit(dist["resourcesAPI"]).path.rsplit("/", 1)[-1]))
            selected.append(Dataset(
                "cost_report", COST_SERIES_ID, COST_PAGE, version,
                dist.get("issued") or item.get("issued"), dist.get("modified") or item.get("modified"),
                dist["downloadURL"], item["describedBy"]["downloadURL"], dist.get("license"),
                year, start.isoformat(), end.isoformat(),
            ))
        return selected
    except (KeyError, TypeError, AttributeError, ValueError) as error:
        raise IngestionError(f"Unexpected Hospital Provider Cost Report schema at {COST_CATALOG}: {error}") from error


def care_dataset(item: dict, source: str, identifier: str) -> Dataset:
    try:
        if item["identifier"] != identifier:
            raise IngestionError(f"CMS metastore returned the wrong dataset for {identifier}")
        dist = _csv_distribution(item)
        released = date.fromisoformat(item["released"]).isoformat()
        return Dataset(
            source, identifier, f"{CARE_COMPARE}/dataset/{identifier}", released, released,
            item.get("modified"), dist["downloadURL"], dist["describedBy"],
            dist.get("license") or item.get("license"),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise IngestionError(f"Unexpected schema at {CARE_METADATA}/{identifier}: {error}") from error


def archive_url(catalog: dict, released: str) -> str:
    try:
        archives = [item for item in catalog["data"] if item["type"] == "theme" and item["theme"] == "hospitals"]
        matches = [item["url"] for item in archives if item["date"] == released]
        if len(matches) == 1:
            return urljoin(CARE_ARCHIVE, matches[0])
        dates = ", ".join(sorted({item["date"] for item in archives}, reverse=True))
        raise IngestionError(
            f"Expected one CMS hospital archive for {released}; found {len(matches)}. Published dates: {dates}"
        )
    except (KeyError, TypeError, ValueError) as error:
        raise IngestionError(f"Unexpected archive listing at {CARE_ARCHIVE_CATALOG}: {error}") from error


def _archive_datasets(artifact, data_dir, released: str) -> list[Dataset]:
    try:
        with artifact.open(data_dir) as stream, ZipFile(stream) as archive:
            files = [member for member in archive.namelist() if not member.endswith("/")]
    except (OSError, BadZipFile) as error:
        raise IngestionError(f"Cannot open CMS hospital archive {artifact.resolved_url}: {error}") from error
    sources = []
    for source, identifier, basename in CARE_SOURCES:
        matches = [member for member in files if PurePosixPath(member).name.casefold() == basename.casefold()]
        if len(matches) != 1:
            raise IngestionError(
                f"{artifact.resolved_url}: expected one ZIP member {basename!r}, found {len(matches)}. "
                "Choose a published archive date that includes both requested files."
            )
        sources.append(Dataset(
            source, identifier, f"{CARE_COMPARE}/dataset/{identifier}", released, released, None,
            artifact.requested_url, CARE_DICTIONARY, None, archive_member=matches[0],
        ))
    return sources


def discover(fetch, data_dir, start_year: int, end_year: int, archive_release: str | None = None) -> list[Dataset]:
    def metadata(url):
        artifact = fetch(url, "json")
        try:
            with artifact.open(data_dir) as handle:
                return json.load(handle)
        except (ValueError, UnicodeError) as error:
            raise IngestionError(f"CMS catalog returned invalid JSON at {url}: {error}") from error

    sources = cost_datasets(metadata(COST_CATALOG), start_year, end_year)
    if archive_release:
        url = archive_url(metadata(CARE_ARCHIVE_CATALOG), archive_release)
        return sources + _archive_datasets(fetch(url, "zip"), data_dir, archive_release)
    for source, identifier, _ in CARE_SOURCES:
        sources.append(care_dataset(metadata(f"{CARE_METADATA}/{identifier}"), source, identifier))
    return sources
