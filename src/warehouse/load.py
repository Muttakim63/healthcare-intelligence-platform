"""Load an immutable CMS file snapshot and publish typed PostgreSQL relations."""

import hashlib
import json
import logging
import re
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from psycopg import Error as DatabaseError
from psycopg import sql
from psycopg.types.json import Jsonb

from src.ingestion.artifacts import IngestionError
from src.ingestion.profiling import (
    FINANCIAL_SOURCE,
    QUALITY_SOURCE,
    REFERENCE_SOURCE,
    Profile,
    open_source_csv,
)
from src.ingestion.reconcile import reconcile
from src.ingestion.schema import MISSING
from src.ingestion.snapshot import SnapshotInput, profile_input, verify_manifest

LOGGER = logging.getLogger(__name__)
WAREHOUSE_CONTRACT_VERSION = 1
WAREHOUSE_LOCK = (71402, 1)

EXTRA_FIELDS = {
    FINANCIAL_SOURCE: {
        "Total Costs": "total_costs",
        "Net Income from Service to Patients": "reported_patient_service_income",
    },
    QUALITY_SOURCE: {"Facility Name": "facility_name", "State": "state"},
}
STAGING_FIELDS = {
    FINANCIAL_SOURCE: (
        "facility_id", "report_record_number", "facility_name", "state_code", "fiscal_start", "fiscal_end",
        "net_patient_revenue", "operating_expenses", "reported_patient_service_income", "net_income",
        "total_costs", "beds", "inpatient_days", "available_bed_days", "all_class_discharges",
    ),
    REFERENCE_SOURCE: (
        "facility_id", "facility_name", "city", "state_code", "hospital_type", "ownership",
        "emergency_services", "overall_rating",
    ),
    QUALITY_SOURCE: (
        "facility_id", "facility_name", "state_code", "measure_id", "measure_id_raw", "measure_name",
        "window_start", "window_end", "score_raw", "score", "score_status", "sample_count",
        "footnote", "suppression_footnote",
    ),
}
NULLABLE_TEXT = {
    "facility_id", "report_record_number", "facility_name", "city", "hospital_type",
    "ownership", "emergency_services", "measure_id", "measure_name",
}


def snapshot_fingerprint(years: list[int], entries: list[SnapshotInput]) -> str:
    """Ignore replay timestamps and output paths when identifying a warehouse load."""
    selection = {
        "contract_version": WAREHOUSE_CONTRACT_VERSION,
        "requested_catalog_years": years,
        "inputs": [
            {
                "dataset": asdict(entry.dataset),
                "artifact_sha256": entry.artifact.sha256,
                "dictionary_sha256": entry.dictionary_sha256,
                "record_count": entry.record_count,
            }
            for entry in entries
        ],
    }
    encoded = json.dumps(selection, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _raw_input(cursor, data_dir: Path, entry: SnapshotInput, profile: Profile) -> int:
    dataset, artifact = entry.dataset, entry.artifact
    key = dataset.source, artifact.sha256, dataset.archive_member or ""
    cursor.execute(
        """
        INSERT INTO raw.cms_input
            (source_name, artifact_sha256, archive_member, header_names, artifact_bytes, parsed_rows)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (source_name, artifact_sha256, archive_member) DO NOTHING
        RETURNING input_id
        """,
        (*key, profile.columns, artifact.byte_count, entry.record_count),
    )
    result = cursor.fetchone()
    if result is None:
        cursor.execute(
            """SELECT input_id, header_names, artifact_bytes, parsed_rows FROM raw.cms_input
               WHERE source_name = %s AND artifact_sha256 = %s AND archive_member = %s""",
            key,
        )
        input_id, headers, stored_bytes, stored_rows = cursor.fetchone()
        if (headers, stored_bytes, stored_rows) != (profile.columns, artifact.byte_count, entry.record_count):
            raise IngestionError(f"Recorded raw inventory differs from {dataset.key}")
        return input_id

    input_id = result[0]
    with open_source_csv(data_dir, dataset, artifact) as (columns, rows):
        if columns != profile.columns:
            raise IngestionError(f"{dataset.key}: headers changed after profiling")
        row_count = 0
        with cursor.copy(
            """COPY raw.cms_record (source_name, input_id, source_record_number, source_values)
               FROM STDIN"""
        ) as copy:
            for row_count, values in rows:
                copy.write_row((dataset.source, input_id, row_count, Jsonb(dict(zip(columns, values, strict=True)))))
        if row_count != entry.record_count:
            raise IngestionError(f"{dataset.key}: copied {row_count} records, expected {entry.record_count}")
    return input_id


def _typed_values(record, fields):
    values = record.values
    state = values.get("state", "")
    state_code = state.upper() if state.casefold() not in MISSING and re.fullmatch(r"[A-Za-z]{2}", state) else None
    projected = dict(values, state_code=state_code, sample_count=values.get("sample"))
    for name in fields:
        value = projected[name]
        if name in NULLABLE_TEXT and isinstance(value, str) and value.casefold() in MISSING:
            value = None
        yield value


def _load_input(cursor, data_dir: Path, snapshot_id: int, entry: SnapshotInput, profile: Profile) -> None:
    dataset, artifact = entry.dataset, entry.artifact
    input_id = _raw_input(cursor, data_dir, entry, profile)
    cursor.execute(
        """
        INSERT INTO meta.snapshot_input (
            snapshot_id, input_id, source_name, input_key, dataset_id, source_version, catalog_year,
            published_on, modified_on, resolved_url, extracted_at, dictionary_sha256, expected_rows, reporting_period
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            snapshot_id, input_id, dataset.source, dataset.key, dataset.dataset_id, dataset.source_version,
            dataset.catalog_year, dataset.publication_date, dataset.source_modified, artifact.resolved_url,
            artifact.extracted_at_utc, entry.dictionary_sha256, entry.record_count, Jsonb(entry.reporting_period),
        ),
    )
    fields = STAGING_FIELDS[dataset.source]
    columns = ("snapshot_id", "input_id", "source_record_number", "row_status", *fields)
    statement = sql.SQL("COPY {} ({}) FROM STDIN").format(
        sql.Identifier("staging", dataset.source),
        sql.SQL(", ").join(map(sql.Identifier, columns)),
    )
    with cursor.copy(statement) as copy:
        for record in profile.records:
            copy.write_row((snapshot_id, input_id, record.number, record.status, *_typed_values(record, fields)))
    LOGGER.info("Staged %s: %s rows", dataset.key, entry.record_count)


def _summary(cursor, snapshot_id: int, expected_inputs: int) -> dict:
    cursor.execute(
        """
        SELECT input_key, expected_rows, raw_rows, staged_rows, usable_key_rows, eligible_fact_rows, fact_rows
        FROM meta.v_input_reconciliation WHERE snapshot_id = %s ORDER BY input_key
        """,
        (snapshot_id,),
    )
    columns = [column.name for column in cursor.description]
    inputs = [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
    if len(inputs) != expected_inputs:
        raise IngestionError(f"Snapshot {snapshot_id}: expected {expected_inputs} reconciled inputs")
    for item in inputs:
        if (item["expected_rows"] != item["raw_rows"] or item["raw_rows"] != item["staged_rows"]
                or item["eligible_fact_rows"] != item["fact_rows"]):
            raise IngestionError(f"Reconciliation failed for {item['input_key']}: {item}")
    cursor.execute("SELECT COUNT(*) FROM analytics.dim_hospital WHERE snapshot_id = %s", (snapshot_id,))
    hospitals = cursor.fetchone()[0]
    cursor.execute("SELECT snapshot_id = %s FROM meta.active_snapshot", (snapshot_id,))
    return {"inputs": inputs, "hospital_dimension_rows": hospitals, "active": cursor.fetchone()[0]}


def load_snapshot(conn, data_dir: Path, manifest_path: Path, *, activate: bool = False) -> dict:
    """Audit each attempt while committing data and activation in a single transaction."""
    run_id = uuid4()
    conn.execute(
        "INSERT INTO meta.ingestion_run (run_id, manifest_filename, status) VALUES (%s, %s, 'running')",
        (run_id, manifest_path.name),
    )
    manifest_sha = None
    try:
        manifest_bytes = manifest_path.read_bytes()
        manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
        manifest = json.loads(manifest_bytes)
        entries = verify_manifest(data_dir, manifest)
        years = manifest["requested_catalog_years"]
        fingerprint = snapshot_fingerprint(years, entries)
        with conn.transaction(), conn.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", WAREHOUSE_LOCK)
            cursor.execute("SELECT snapshot_id FROM meta.snapshot WHERE snapshot_sha256 = %s", (fingerprint,))
            existing = cursor.fetchone()
            status = "skipped" if existing else "loaded"
            if existing:
                snapshot_id = existing[0]
            else:
                profiles = [profile_input(data_dir, entry, EXTRA_FIELDS.get(entry.dataset.source)) for entry in entries]
                reconcile(profiles, *years)
                cursor.execute(
                    """
                    INSERT INTO meta.snapshot (snapshot_sha256, manifest_run_id, manifest, first_catalog_year, last_catalog_year)
                    VALUES (%s, %s, %s, %s, %s) RETURNING snapshot_id
                    """,
                    (fingerprint, manifest["run_id"], Jsonb(manifest), *years),
                )
                snapshot_id = cursor.fetchone()[0]
                for entry, profile in zip(entries, profiles, strict=True):
                    _load_input(cursor, data_dir, snapshot_id, entry, profile)
                cursor.execute("SELECT analytics.build_snapshot(%s)", (snapshot_id,))
                cursor.execute("""
                    ANALYZE analytics.fact_hospital_fiscal, analytics.fact_hospital_quality, analytics.dim_hospital,
                            analytics.dim_period, staging.cost_report, staging.hospital_reference, staging.hospital_quality
                """)

            activation = """
                INSERT INTO meta.active_snapshot (snapshot_id) VALUES (%s)
                ON CONFLICT (singleton) DO NOTHING
            """
            if activate:
                activation = """
                    INSERT INTO meta.active_snapshot (snapshot_id) VALUES (%s)
                    ON CONFLICT (singleton) DO UPDATE
                    SET snapshot_id = EXCLUDED.snapshot_id, activated_at = clock_timestamp()
                    WHERE meta.active_snapshot.snapshot_id <> EXCLUDED.snapshot_id
                """
            cursor.execute(activation, (snapshot_id,))
            summary = _summary(cursor, snapshot_id, len(entries))
            cursor.execute(
                """
                UPDATE meta.ingestion_run
                SET manifest_sha256 = %s, snapshot_id = %s, status = %s, summary = %s, finished_at = clock_timestamp()
                WHERE run_id = %s
                """,
                (manifest_sha, snapshot_id, status, Jsonb(summary), run_id),
            )
        return {"run_id": str(run_id), "snapshot_id": snapshot_id, "status": status, **summary}
    except (Exception, KeyboardInterrupt) as error:
        try:
            conn.execute(
                """UPDATE meta.ingestion_run SET manifest_sha256 = %s, status = 'failed', error = %s,
                   finished_at = clock_timestamp() WHERE run_id = %s""",
                (manifest_sha, str(error) or type(error).__name__, run_id),
            )
        except DatabaseError as audit_error:
            LOGGER.error("Could not update failed ingestion run %s: %s", run_id, audit_error)
        raise
