"""Read a pinned dbt release in a read-only PostgreSQL transaction."""

import os
from dataclasses import dataclass

import pandas as pd


@dataclass
class WarehouseExtract:
    provenance: dict
    annual: pd.DataFrame
    quality_coverage: pd.DataFrame


def read_snapshot(schema_prefix: str, manifest_run_id: str) -> WarehouseExtract:
    """Use libpq settings or DATABASE_URL, with no writes to the warehouse."""
    import psycopg
    from psycopg import sql
    from psycopg.rows import dict_row

    models = {
        "snapshot": ("staging", "stg_warehouse_snapshot"),
        "annual_periods": ("intermediate", "int_annual_fiscal_periods"),
        "financial_fact": ("core", "fct_hospital_financial"),
        "quality_fact": ("core", "fct_hospital_quality"),
        "hospital": ("core", "dim_hospital"),
        "scorecard": ("marts", "hospital_operations_scorecard"),
        "financial": ("marts", "hospital_financial_overview"),
        "utilization": ("marts", "utilization_trends"),
        "quality": ("marts", "quality_measure_comparison"),
    }
    relations = {key: (f"{schema_prefix}_{layer}", name) for key, (layer, name) in models.items()}
    if not schema_prefix or any(len(schema.encode()) > 63 for schema, _ in relations.values()):
        raise ValueError("Use a nonempty dbt schema prefix within PostgreSQL's identifier limit")
    identifiers = {key: sql.Identifier(*relation) for key, relation in relations.items()}

    with psycopg.connect(
        os.environ.get("DATABASE_URL", ""), autocommit=True, connect_timeout=10,
        application_name="healthcare_phase5", row_factory=dict_row,
    ) as connection, connection.transaction():
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")

        def read(query, params=None):
            return connection.execute(sql.SQL(query).format(**identifiers), params).fetchall()

        snapshots = read("""
            select d.snapshot_id, d.snapshot_sha256, d.manifest_run_id,
                   d.first_catalog_year, d.last_catalog_year,
                   current_setting('server_version') as postgres_version
            from {snapshot} d
            join meta.active_snapshot a using (snapshot_id)
            join meta.snapshot s using (snapshot_id)
            where d.snapshot_sha256 = s.snapshot_sha256 and d.manifest_run_id = s.manifest_run_id
        """)
        if len(snapshots) != 1 or snapshots[0]["manifest_run_id"] != manifest_run_id:
            raise ValueError("The dbt build and active PostgreSQL snapshot must match the requested CMS manifest")
        provenance = snapshots[0]
        params = (provenance["snapshot_id"],)
        provenance["relations"] = {key: ".".join(value) for key, value in relations.items()}
        provenance["source_inputs"] = read("""
            select s.input_key, s.source_name, s.dataset_id, s.source_version, s.catalog_year,
                   s.published_on, s.modified_on, s.extracted_at, s.resolved_url,
                   s.dictionary_sha256, s.reporting_period, s.expected_rows,
                   r.artifact_sha256, r.archive_member, r.parsed_rows
            from meta.snapshot_input s
            join raw.cms_input r using (input_id, source_name)
            where s.snapshot_id = %s
            order by s.input_key
        """, params)
        if not provenance["source_inputs"] or any(
            source["expected_rows"] != source["parsed_rows"] for source in provenance["source_inputs"]
        ):
            raise ValueError("CMS source metadata is empty or does not reconcile to registered raw inputs")

        provenance["row_counts"] = read("""
            select (select count(*) from raw.cms_record) as raw_records_all_snapshots,
                   (select count(*) from meta.snapshot) as warehouse_snapshots,
                   (select count(*) from {financial_fact} where snapshot_id = %(id)s) as fiscal_facts,
                   (select count(*) from {quality_fact} where snapshot_id = %(id)s) as quality_facts,
                   (select count(*) from {annual_periods} where snapshot_id = %(id)s) as annual_periods,
                   (select count(*) from {scorecard} where snapshot_id = %(id)s) as annual_scorecard
        """, {"id": params[0]})[0]

        annual = read("""
            select s.*, h.ownership, h.has_roster, f.reported_patient_service_income,
                   f.input_id as cost_input_id, f.source_record_number as cost_source_record_number,
                   u.period_id as utilization_period_id, u.total_costs,
                   u.total_cost_per_inpatient_day, u.total_cost_per_inpatient_discharge
            from {scorecard} s
            left join {financial} f using (snapshot_id, facility_id, period_id)
            left join {utilization} u using (snapshot_id, facility_id, period_id)
            left join {hospital} h using (snapshot_id, facility_id)
            where s.snapshot_id = %s
            order by s.fiscal_end_year, s.facility_id, s.period_id
        """, params)
        counts = provenance["row_counts"]
        if not annual or len(annual) != counts["annual_scorecard"] or len(annual) != counts["annual_periods"]:
            raise ValueError("Annual scorecard and selected annual periods do not reconcile")
        if any(any(row[key] is None for key in ("has_roster", "cost_input_id", "utilization_period_id"))
               for row in annual):
            raise ValueError("A scorecard row is missing its hospital dimension, financial or utilization record")

        quality = read("""
            select measure_id, window_start, window_end, score_status, fiscal_alignment,
                   count(*) as facility_rows
            from {quality}
            where snapshot_id = %s
            group by 1, 2, 3, 4, 5
            order by 1, 2, 3, 4, 5
        """, params)
        if sum(row["facility_rows"] for row in quality) != counts["quality_facts"]:
            raise ValueError("Quality comparison coverage does not reconcile to the quality fact")

    return WarehouseExtract(provenance, pd.DataFrame.from_records(annual), pd.DataFrame.from_records(
        quality, columns=["measure_id", "window_start", "window_end", "score_status", "fiscal_alignment", "facility_rows"],
    ))
