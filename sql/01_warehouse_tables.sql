BEGIN;

CREATE TABLE IF NOT EXISTS raw.cms_input (
    input_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_name text NOT NULL CHECK (source_name IN ('cost_report', 'hospital_reference', 'hospital_quality')),
    artifact_sha256 text NOT NULL CHECK (artifact_sha256 ~ '^[0-9a-f]{64}$'),
    archive_member text NOT NULL DEFAULT '',
    header_names text[] NOT NULL CHECK (cardinality(header_names) > 0),
    artifact_bytes bigint NOT NULL CHECK (artifact_bytes > 0),
    parsed_rows integer NOT NULL CHECK (parsed_rows > 0),
    UNIQUE (source_name, input_id),
    UNIQUE (source_name, artifact_sha256, archive_member)
);

CREATE TABLE IF NOT EXISTS raw.cms_record (
    source_name text NOT NULL,
    input_id bigint NOT NULL,
    source_record_number integer NOT NULL CHECK (source_record_number > 0),
    source_values jsonb NOT NULL CHECK (jsonb_typeof(source_values) = 'object'),
    PRIMARY KEY (source_name, input_id, source_record_number),
    FOREIGN KEY (source_name, input_id) REFERENCES raw.cms_input (source_name, input_id)
) PARTITION BY LIST (source_name);

CREATE TABLE IF NOT EXISTS raw.cost_report
    PARTITION OF raw.cms_record FOR VALUES IN ('cost_report');
CREATE TABLE IF NOT EXISTS raw.hospital_reference
    PARTITION OF raw.cms_record FOR VALUES IN ('hospital_reference');
CREATE TABLE IF NOT EXISTS raw.hospital_quality
    PARTITION OF raw.cms_record FOR VALUES IN ('hospital_quality');

CREATE TABLE IF NOT EXISTS meta.snapshot (
    snapshot_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    snapshot_sha256 text NOT NULL UNIQUE CHECK (snapshot_sha256 ~ '^[0-9a-f]{64}$'),
    manifest_run_id text NOT NULL,
    manifest jsonb NOT NULL,
    first_catalog_year integer NOT NULL,
    last_catalog_year integer NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (first_catalog_year <= last_catalog_year)
);

CREATE TABLE IF NOT EXISTS meta.snapshot_input (
    snapshot_id bigint NOT NULL REFERENCES meta.snapshot,
    input_id bigint NOT NULL,
    source_name text NOT NULL,
    input_key text NOT NULL,
    dataset_id text NOT NULL,
    source_version text NOT NULL,
    catalog_year integer,
    published_on date,
    modified_on date,
    resolved_url text NOT NULL,
    extracted_at timestamptz NOT NULL,
    dictionary_sha256 text NOT NULL CHECK (dictionary_sha256 ~ '^[0-9a-f]{64}$'),
    expected_rows integer NOT NULL CHECK (expected_rows > 0),
    reporting_period jsonb NOT NULL,
    PRIMARY KEY (snapshot_id, input_id),
    UNIQUE (snapshot_id, input_key),
    FOREIGN KEY (source_name, input_id) REFERENCES raw.cms_input (source_name, input_id),
    CHECK ((source_name = 'cost_report') = (catalog_year IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS meta.ingestion_run (
    run_id uuid PRIMARY KEY,
    manifest_filename text NOT NULL,
    manifest_sha256 text CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
    started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    finished_at timestamptz,
    snapshot_id bigint REFERENCES meta.snapshot,
    status text NOT NULL CHECK (status IN ('running', 'loaded', 'skipped', 'failed')),
    summary jsonb NOT NULL DEFAULT '{}',
    error text,
    CHECK ((status = 'running') = (finished_at IS NULL)),
    CHECK ((status IN ('loaded', 'skipped')) = (snapshot_id IS NOT NULL)),
    CHECK ((status = 'failed') = (error IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS meta.active_snapshot (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    snapshot_id bigint NOT NULL REFERENCES meta.snapshot,
    activated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS staging.cost_report (
    snapshot_id bigint NOT NULL,
    input_id bigint NOT NULL,
    source_record_number integer NOT NULL,
    source_name text GENERATED ALWAYS AS ('cost_report'::text) STORED,
    row_status text NOT NULL,
    facility_id text CHECK (facility_id ~ '^[A-Z0-9]{6}$'),
    report_record_number text,
    facility_name text,
    state_code text CHECK (state_code ~ '^[A-Z]{2}$'),
    fiscal_start date,
    fiscal_end date,
    net_patient_revenue numeric,
    operating_expenses numeric,
    reported_patient_service_income numeric,
    net_income numeric,
    total_costs numeric,
    beds numeric CHECK (beds >= 0),
    inpatient_days numeric CHECK (inpatient_days >= 0),
    available_bed_days numeric CHECK (available_bed_days >= 0),
    all_class_discharges numeric CHECK (all_class_discharges >= 0),
    PRIMARY KEY (snapshot_id, input_id, source_record_number),
    FOREIGN KEY (snapshot_id, input_id) REFERENCES meta.snapshot_input,
    FOREIGN KEY (source_name, input_id, source_record_number) REFERENCES raw.cms_record,
    CHECK (row_status <> 'usable' OR
        (facility_id IS NOT NULL AND report_record_number IS NOT NULL AND
         fiscal_start IS NOT NULL AND fiscal_end IS NOT NULL AND fiscal_start <= fiscal_end))
);

CREATE TABLE IF NOT EXISTS staging.hospital_reference (
    snapshot_id bigint NOT NULL,
    input_id bigint NOT NULL,
    source_record_number integer NOT NULL,
    source_name text GENERATED ALWAYS AS ('hospital_reference'::text) STORED,
    row_status text NOT NULL,
    facility_id text CHECK (facility_id ~ '^[A-Z0-9]{6}$'),
    facility_name text,
    city text,
    state_code text CHECK (state_code ~ '^[A-Z]{2}$'),
    hospital_type text,
    ownership text,
    emergency_services text,
    overall_rating smallint CHECK (overall_rating BETWEEN 1 AND 5),
    PRIMARY KEY (snapshot_id, input_id, source_record_number),
    FOREIGN KEY (snapshot_id, input_id) REFERENCES meta.snapshot_input,
    FOREIGN KEY (source_name, input_id, source_record_number) REFERENCES raw.cms_record,
    CHECK (row_status <> 'usable' OR facility_id IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS staging.hospital_quality (
    snapshot_id bigint NOT NULL,
    input_id bigint NOT NULL,
    source_record_number integer NOT NULL,
    source_name text GENERATED ALWAYS AS ('hospital_quality'::text) STORED,
    row_status text NOT NULL,
    facility_id text CHECK (facility_id ~ '^[A-Z0-9]{6}$'),
    facility_name text,
    state_code text CHECK (state_code ~ '^[A-Z]{2}$'),
    measure_id text,
    measure_id_raw text,
    measure_name text,
    window_start date,
    window_end date,
    score_raw text NOT NULL,
    score numeric,
    score_status text NOT NULL CHECK (score_status IN
        ('reported_numeric', 'reported_text', 'suppressed', 'unavailable', 'not_applicable', 'invalid')),
    sample_count integer CHECK (sample_count >= 0),
    footnote text NOT NULL,
    suppression_footnote boolean NOT NULL,
    PRIMARY KEY (snapshot_id, input_id, source_record_number),
    FOREIGN KEY (snapshot_id, input_id) REFERENCES meta.snapshot_input,
    FOREIGN KEY (source_name, input_id, source_record_number) REFERENCES raw.cms_record,
    CHECK (row_status <> 'usable' OR
        (facility_id IS NOT NULL AND measure_id IS NOT NULL AND
         window_start IS NOT NULL AND window_end IS NOT NULL AND window_start <= window_end))
);

CREATE TABLE IF NOT EXISTS analytics.dim_geography (
    state_code text PRIMARY KEY CHECK (state_code ~ '^[A-Z]{2}$')
);

CREATE TABLE IF NOT EXISTS analytics.dim_hospital (
    snapshot_id bigint NOT NULL REFERENCES meta.snapshot,
    facility_id text NOT NULL CHECK (facility_id ~ '^[A-Z0-9]{6}$'),
    facility_name text,
    display_name_source text NOT NULL CHECK (display_name_source IN ('roster', 'cost_report', 'quality')),
    roster_state_code text REFERENCES analytics.dim_geography,
    roster_city text,
    hospital_type text,
    ownership text,
    roster_published_on date,
    has_roster boolean NOT NULL,
    PRIMARY KEY (snapshot_id, facility_id)
);

CREATE TABLE IF NOT EXISTS analytics.dim_period (
    period_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    period_kind text NOT NULL CHECK (period_kind IN ('fiscal', 'quality')),
    period_start date NOT NULL,
    period_end date NOT NULL,
    end_year integer GENERATED ALWAYS AS (EXTRACT(YEAR FROM period_end)::integer) STORED,
    inclusive_days integer GENERATED ALWAYS AS (period_end - period_start + 1) STORED,
    CHECK (period_start <= period_end),
    UNIQUE (period_kind, period_start, period_end),
    UNIQUE (period_id, period_kind)
);

CREATE TABLE IF NOT EXISTS analytics.dim_quality_measure (
    measure_id text PRIMARY KEY,
    measure_name text NOT NULL,
    score_unit text NOT NULL CHECK (score_unit IN ('minutes', 'fraction')),
    better_direction text NOT NULL CHECK (better_direction IN ('lower', 'higher'))
);

CREATE TABLE IF NOT EXISTS analytics.fact_hospital_fiscal (
    snapshot_id bigint NOT NULL,
    facility_id text NOT NULL,
    period_id bigint NOT NULL,
    period_kind text GENERATED ALWAYS AS ('fiscal'::text) STORED,
    state_code text REFERENCES analytics.dim_geography,
    input_id bigint NOT NULL,
    source_record_number integer NOT NULL,
    report_record_number text NOT NULL,
    net_patient_revenue numeric,
    operating_expenses numeric,
    reported_patient_service_income numeric,
    net_income numeric,
    total_costs numeric,
    beds numeric CHECK (beds >= 0),
    inpatient_days numeric CHECK (inpatient_days >= 0),
    available_bed_days numeric CHECK (available_bed_days >= 0),
    all_class_discharges numeric CHECK (all_class_discharges >= 0),
    PRIMARY KEY (snapshot_id, facility_id, period_id),
    UNIQUE (snapshot_id, input_id, source_record_number),
    FOREIGN KEY (snapshot_id, facility_id) REFERENCES analytics.dim_hospital,
    FOREIGN KEY (period_id, period_kind) REFERENCES analytics.dim_period (period_id, period_kind),
    FOREIGN KEY (snapshot_id, input_id, source_record_number) REFERENCES staging.cost_report
);

CREATE TABLE IF NOT EXISTS analytics.fact_hospital_quality (
    snapshot_id bigint NOT NULL,
    facility_id text NOT NULL,
    measure_id text NOT NULL REFERENCES analytics.dim_quality_measure,
    period_id bigint NOT NULL,
    period_kind text GENERATED ALWAYS AS ('quality'::text) STORED,
    state_code text REFERENCES analytics.dim_geography,
    input_id bigint NOT NULL,
    source_record_number integer NOT NULL,
    score numeric CHECK (score >= 0 AND (measure_id <> 'OP_22' OR score <= 1)),
    score_status text NOT NULL CHECK (score_status IN
        ('reported_numeric', 'reported_text', 'suppressed', 'unavailable', 'not_applicable', 'invalid')),
    sample_count integer CHECK (sample_count >= 0),
    suppression_footnote boolean NOT NULL,
    footnote text NOT NULL,
    PRIMARY KEY (snapshot_id, facility_id, measure_id, period_id),
    UNIQUE (snapshot_id, input_id, source_record_number),
    FOREIGN KEY (snapshot_id, facility_id) REFERENCES analytics.dim_hospital,
    FOREIGN KEY (period_id, period_kind) REFERENCES analytics.dim_period (period_id, period_kind),
    FOREIGN KEY (snapshot_id, input_id, source_record_number) REFERENCES staging.hospital_quality,
    CHECK ((score IS NOT NULL) = (score_status = 'reported_numeric'))
);

CREATE UNIQUE INDEX IF NOT EXISTS staging_cost_usable_period_idx
    ON staging.cost_report (snapshot_id, facility_id, fiscal_start, fiscal_end)
    WHERE row_status = 'usable';
CREATE UNIQUE INDEX IF NOT EXISTS staging_reference_usable_facility_idx
    ON staging.hospital_reference (snapshot_id, facility_id)
    WHERE row_status = 'usable';
CREATE UNIQUE INDEX IF NOT EXISTS staging_quality_usable_window_idx
    ON staging.hospital_quality (snapshot_id, facility_id, measure_id, window_start, window_end)
    WHERE row_status = 'usable';
CREATE INDEX IF NOT EXISTS fiscal_snapshot_state_period_idx
    ON analytics.fact_hospital_fiscal (snapshot_id, state_code, period_id);
CREATE INDEX IF NOT EXISTS quality_reported_measure_window_score_idx
    ON analytics.fact_hospital_quality (snapshot_id, measure_id, period_id, score)
    WHERE score_status = 'reported_numeric';

COMMIT;
