-- Which fiscal filings require review prior to annual comparison?
WITH staged AS (
    SELECT f.*, EXTRACT(YEAR FROM f.fiscal_end)::integer AS fiscal_end_year,
           CASE WHEN f.fiscal_end >= f.fiscal_start THEN f.fiscal_end - f.fiscal_start + 1 END AS period_days
    FROM staging.cost_report AS f
    JOIN meta.active_snapshot AS a USING (snapshot_id)
),
distinct_periods AS (
    SELECT DISTINCT facility_id, fiscal_end_year, fiscal_start, fiscal_end
    FROM staged
    WHERE facility_id IS NOT NULL AND period_days IS NOT NULL
),
period_counts AS (
    SELECT facility_id, fiscal_end_year, COUNT(*) AS distinct_periods_in_end_year
    FROM distinct_periods
    GROUP BY facility_id, fiscal_end_year
),
review AS (
    SELECT s.*, p.distinct_periods_in_end_year,
           ROW_NUMBER() OVER (
               PARTITION BY s.facility_id, s.fiscal_end_year
               ORDER BY s.fiscal_start, s.fiscal_end, s.input_id, s.source_record_number
           ) AS display_order
    FROM staged AS s
    LEFT JOIN period_counts AS p USING (facility_id, fiscal_end_year)
)
SELECT r.facility_id, r.report_record_number, i.input_key, i.catalog_year, r.source_record_number,
       r.fiscal_start, r.fiscal_end, r.period_days, r.row_status, r.distinct_periods_in_end_year, r.display_order,
       COALESCE(r.inpatient_days > r.available_bed_days, false) AS above_available_bed_days
FROM review AS r
JOIN meta.snapshot_input AS i USING (snapshot_id, input_id)
WHERE r.row_status <> 'usable' OR r.period_days NOT BETWEEN 350 AND 380
   OR r.distinct_periods_in_end_year > 1 OR r.inpatient_days > r.available_bed_days
ORDER BY r.facility_id NULLS LAST, r.fiscal_end_year, r.display_order;
