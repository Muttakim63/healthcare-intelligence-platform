BEGIN;

INSERT INTO analytics.dim_quality_measure (measure_id, measure_name, score_unit, better_direction)
VALUES
    ('OP_18B', 'ED visit duration for the eligible discharged cohort', 'minutes', 'lower'),
    ('OP_22', 'ED patients who left without being seen', 'fraction', 'lower')
ON CONFLICT (measure_id) DO NOTHING;

CREATE OR REPLACE FUNCTION analytics.build_snapshot(target_snapshot bigint)
RETURNS void
LANGUAGE plpgsql
AS $build$
BEGIN
    INSERT INTO analytics.dim_geography (state_code)
    SELECT state_code
    FROM (
        SELECT state_code FROM staging.cost_report WHERE snapshot_id = target_snapshot
        UNION
        SELECT state_code FROM staging.hospital_reference WHERE snapshot_id = target_snapshot
        UNION
        SELECT state_code FROM staging.hospital_quality WHERE snapshot_id = target_snapshot
    ) AS states
    WHERE state_code IS NOT NULL
    ORDER BY state_code
    ON CONFLICT DO NOTHING;

    INSERT INTO analytics.dim_hospital (
        snapshot_id, facility_id, facility_name, display_name_source, roster_state_code, roster_city,
        hospital_type, ownership, roster_published_on, has_roster
    )
    WITH name_candidates AS (
        SELECT facility_id, facility_name, 'roster' AS name_source, 1 AS priority,
               NULL::date AS recent_date, input_id, source_record_number
        FROM staging.hospital_reference
        WHERE snapshot_id = target_snapshot AND row_status = 'usable'
        UNION ALL
        SELECT facility_id, facility_name, 'cost_report', CASE WHEN row_status = 'usable' THEN 2 ELSE 4 END,
               fiscal_end, input_id, source_record_number
        FROM staging.cost_report
        WHERE snapshot_id = target_snapshot AND facility_id IS NOT NULL
        UNION ALL
        SELECT facility_id, facility_name, 'quality', 3, window_end, input_id, source_record_number
        FROM staging.hospital_quality
        WHERE snapshot_id = target_snapshot AND facility_id IS NOT NULL
    ),
    names AS (
        SELECT facility_id, facility_name, name_source,
               ROW_NUMBER() OVER (
                   PARTITION BY facility_id
                   ORDER BY facility_name IS NULL, priority, recent_date DESC NULLS LAST,
                            input_id, source_record_number
               ) AS preference
        FROM name_candidates
    )
    SELECT target_snapshot, n.facility_id, n.facility_name, n.name_source, r.state_code, r.city,
           r.hospital_type, r.ownership, i.published_on, r.facility_id IS NOT NULL
    FROM names AS n
    LEFT JOIN staging.hospital_reference AS r
        ON r.snapshot_id = target_snapshot AND r.facility_id = n.facility_id AND r.row_status = 'usable'
    LEFT JOIN meta.snapshot_input AS i ON i.snapshot_id = r.snapshot_id AND i.input_id = r.input_id
    WHERE n.preference = 1;

    INSERT INTO analytics.dim_period (period_kind, period_start, period_end)
    SELECT period_kind, period_start, period_end
    FROM (
        SELECT 'fiscal'::text AS period_kind, fiscal_start AS period_start, fiscal_end AS period_end
        FROM staging.cost_report
        WHERE snapshot_id = target_snapshot AND row_status = 'usable'
        UNION
        SELECT 'quality', q.window_start, q.window_end
        FROM staging.hospital_quality AS q
        JOIN analytics.dim_quality_measure AS m USING (measure_id)
        WHERE q.snapshot_id = target_snapshot AND q.row_status = 'usable'
    ) AS periods
    ORDER BY period_kind, period_start, period_end
    ON CONFLICT (period_kind, period_start, period_end) DO NOTHING;

    INSERT INTO analytics.fact_hospital_fiscal (
        snapshot_id, facility_id, period_id, state_code, input_id, source_record_number, report_record_number,
        net_patient_revenue, operating_expenses, reported_patient_service_income, net_income, total_costs,
        beds, inpatient_days, available_bed_days, all_class_discharges
    )
    SELECT f.snapshot_id, f.facility_id, p.period_id, f.state_code, f.input_id, f.source_record_number,
           f.report_record_number, f.net_patient_revenue, f.operating_expenses, f.reported_patient_service_income,
           f.net_income, f.total_costs, f.beds, f.inpatient_days, f.available_bed_days, f.all_class_discharges
    FROM staging.cost_report AS f
    JOIN analytics.dim_period AS p
        ON p.period_kind = 'fiscal' AND p.period_start = f.fiscal_start AND p.period_end = f.fiscal_end
    WHERE f.snapshot_id = target_snapshot AND f.row_status = 'usable';

    INSERT INTO analytics.fact_hospital_quality (
        snapshot_id, facility_id, measure_id, period_id, state_code, input_id, source_record_number,
        score, score_status, sample_count, suppression_footnote, footnote
    )
    SELECT q.snapshot_id, q.facility_id, q.measure_id, p.period_id, q.state_code, q.input_id, q.source_record_number,
           q.score, q.score_status, q.sample_count, q.suppression_footnote, q.footnote
    FROM staging.hospital_quality AS q
    JOIN analytics.dim_quality_measure AS m USING (measure_id)
    JOIN analytics.dim_period AS p
        ON p.period_kind = 'quality' AND p.period_start = q.window_start AND p.period_end = q.window_end
    WHERE q.snapshot_id = target_snapshot AND q.row_status = 'usable';
END;
$build$;

CREATE OR REPLACE VIEW analytics.v_current_hospital AS
SELECT h.*
FROM analytics.dim_hospital AS h
JOIN meta.active_snapshot AS a USING (snapshot_id);

CREATE OR REPLACE VIEW analytics.v_current_fiscal AS
WITH eligibility AS (
    SELECT f.*, p.period_start AS fiscal_start, p.period_end AS fiscal_end,
           p.end_year AS fiscal_end_year, p.inclusive_days AS period_days,
           COALESCE(f.net_patient_revenue > 0 AND f.operating_expenses >= 0, false) AS margin_eligible,
           COALESCE(f.inpatient_days BETWEEN 0 AND f.available_bed_days
                    AND f.available_bed_days > 0, false) AS occupancy_eligible,
           COALESCE(f.total_costs >= 0 AND f.inpatient_days > 0
                    AND (f.available_bed_days IS NULL OR f.inpatient_days <= f.available_bed_days),
                    false) AS cost_per_day_eligible,
           COALESCE(f.total_costs >= 0 AND f.all_class_discharges > 0, false) AS cost_per_discharge_eligible
    FROM analytics.fact_hospital_fiscal AS f
    JOIN meta.active_snapshot AS a USING (snapshot_id)
    JOIN analytics.dim_period AS p USING (period_id, period_kind)
)
SELECT e.*,
       CASE WHEN margin_eligible THEN net_patient_revenue - operating_expenses END AS patient_service_income,
       CASE WHEN margin_eligible
            THEN (net_patient_revenue - operating_expenses) / NULLIF(net_patient_revenue, 0)
       END AS patient_service_operating_margin,
       CASE WHEN occupancy_eligible
            THEN inpatient_days / NULLIF(available_bed_days, 0)
       END AS bed_occupancy,
       CASE WHEN cost_per_day_eligible
            THEN total_costs / NULLIF(inpatient_days, 0)
       END AS total_cost_per_inpatient_day,
       CASE WHEN cost_per_discharge_eligible
            THEN total_costs / NULLIF(all_class_discharges, 0)
       END AS total_cost_per_inpatient_discharge
FROM eligibility AS e;

CREATE OR REPLACE VIEW analytics.v_current_annual_fiscal AS
SELECT candidates.*
FROM (
    SELECT f.*,
           COUNT(*) OVER (PARTITION BY snapshot_id, facility_id, fiscal_end_year) AS full_length_candidates
    FROM analytics.v_current_fiscal AS f
    WHERE period_days BETWEEN 350 AND 380
) AS candidates
WHERE full_length_candidates = 1;

CREATE OR REPLACE VIEW analytics.v_current_quality AS
SELECT q.*, p.period_start AS window_start, p.period_end AS window_end,
       p.end_year AS window_end_year, p.inclusive_days AS window_days,
       m.measure_name, m.score_unit, m.better_direction
FROM analytics.fact_hospital_quality AS q
JOIN meta.active_snapshot AS a USING (snapshot_id)
JOIN analytics.dim_period AS p USING (period_id, period_kind)
JOIN analytics.dim_quality_measure AS m USING (measure_id);

CREATE OR REPLACE VIEW meta.v_input_reconciliation AS
WITH raw_counts AS (
    SELECT input_id, COUNT(*) AS raw_rows FROM raw.cms_record GROUP BY input_id
),
stage_counts AS (
    SELECT snapshot_id, input_id, COUNT(*) AS staged_rows,
           COUNT(*) FILTER (WHERE row_status = 'usable') AS usable_rows,
           COUNT(*) FILTER (WHERE row_status = 'usable') AS eligible_fact_rows
    FROM staging.cost_report GROUP BY snapshot_id, input_id
    UNION ALL
    SELECT snapshot_id, input_id, COUNT(*), COUNT(*) FILTER (WHERE row_status = 'usable'), NULL::bigint
    FROM staging.hospital_reference GROUP BY snapshot_id, input_id
    UNION ALL
    SELECT q.snapshot_id, q.input_id, COUNT(*), COUNT(*) FILTER (WHERE q.row_status = 'usable'),
           COUNT(*) FILTER (WHERE q.row_status = 'usable' AND m.measure_id IS NOT NULL)
    FROM staging.hospital_quality AS q
    LEFT JOIN analytics.dim_quality_measure AS m USING (measure_id)
    GROUP BY q.snapshot_id, q.input_id
),
fact_counts AS (
    SELECT snapshot_id, input_id, COUNT(*) AS fact_rows
    FROM analytics.fact_hospital_fiscal GROUP BY snapshot_id, input_id
    UNION ALL
    SELECT snapshot_id, input_id, COUNT(*)
    FROM analytics.fact_hospital_quality GROUP BY snapshot_id, input_id
)
SELECT i.snapshot_id, i.input_id, i.input_key, i.source_name, i.expected_rows,
       COALESCE(r.raw_rows, 0) AS raw_rows, COALESCE(s.staged_rows, 0) AS staged_rows,
       COALESCE(s.usable_rows, 0) AS usable_key_rows,
       CASE WHEN i.source_name <> 'hospital_reference' THEN COALESCE(s.eligible_fact_rows, 0) END AS eligible_fact_rows,
       CASE WHEN i.source_name <> 'hospital_reference' THEN COALESCE(f.fact_rows, 0) END AS fact_rows
FROM meta.snapshot_input AS i
LEFT JOIN raw_counts AS r USING (input_id)
LEFT JOIN stage_counts AS s USING (snapshot_id, input_id)
LEFT JOIN fact_counts AS f USING (snapshot_id, input_id);

COMMIT;
