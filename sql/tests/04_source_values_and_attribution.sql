DO $test$
BEGIN
    IF EXISTS (
        SELECT 1 FROM raw.cost_report
        WHERE JSONB_TYPEOF(source_values -> 'Provider CCN') IS DISTINCT FROM 'string'
           OR JSONB_TYPEOF(source_values -> 'rpt_rec_num') IS DISTINCT FROM 'string'
           OR JSONB_TYPEOF(source_values -> 'Net Patient Revenue') IS DISTINCT FROM 'string'
    ) OR EXISTS (
        SELECT 1 FROM raw.hospital_reference
        WHERE JSONB_TYPEOF(source_values -> 'Facility ID') IS DISTINCT FROM 'string'
    ) OR EXISTS (
        SELECT 1 FROM raw.hospital_quality
        WHERE JSONB_TYPEOF(source_values -> 'Facility ID') IS DISTINCT FROM 'string'
           OR JSONB_TYPEOF(source_values -> 'Score') IS DISTINCT FROM 'string'
           OR JSONB_TYPEOF(source_values -> 'Footnote') IS DISTINCT FROM 'string'
    ) THEN
        RAISE EXCEPTION 'A preserved CMS text token is missing or retyped';
    END IF;
    IF EXISTS (
        SELECT 1 FROM analytics.fact_hospital_fiscal AS f
        JOIN raw.cost_report AS r USING (input_id, source_record_number)
        WHERE f.facility_id <> UPPER(REGEXP_REPLACE(r.source_values ->> 'Provider CCN', '^\s+|\s+$', '', 'g'))
    ) OR EXISTS (
        SELECT 1 FROM analytics.fact_hospital_quality AS f
        JOIN raw.hospital_quality AS r USING (input_id, source_record_number)
        WHERE f.facility_id <> UPPER(REGEXP_REPLACE(r.source_values ->> 'Facility ID', '^\s+|\s+$', '', 'g'))
    ) THEN
        RAISE EXCEPTION 'A fact identifier no longer matches its original CMS text token';
    END IF;
    IF EXISTS (
        SELECT 1
        FROM analytics.dim_hospital AS h
        LEFT JOIN staging.hospital_reference AS r
            ON h.snapshot_id = r.snapshot_id AND h.facility_id = r.facility_id AND r.row_status = 'usable'
        LEFT JOIN meta.snapshot_input AS i ON i.snapshot_id = r.snapshot_id AND i.input_id = r.input_id
        WHERE h.has_roster IS DISTINCT FROM (r.facility_id IS NOT NULL)
           OR h.roster_published_on IS DISTINCT FROM i.published_on
           OR h.hospital_type IS DISTINCT FROM r.hospital_type
    ) THEN
        RAISE EXCEPTION 'A snapshot hospital attribute was assigned without its selected roster provenance';
    END IF;
END;
$test$;
