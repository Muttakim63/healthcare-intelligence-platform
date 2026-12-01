DO $test$
BEGIN
    IF EXISTS (
        SELECT snapshot_id, facility_id, fiscal_end_year
        FROM analytics.v_current_annual_fiscal
        GROUP BY snapshot_id, facility_id, fiscal_end_year
        HAVING COUNT(*) > 1
    ) OR EXISTS (
        SELECT 1 FROM analytics.v_current_annual_fiscal WHERE period_days NOT BETWEEN 350 AND 380
    ) THEN
        RAISE EXCEPTION 'Annual fiscal cohort violates its facility/end-year grain';
    END IF;
    IF EXISTS (
        SELECT 1
        FROM (
            SELECT fiscal_start, MAX(fiscal_end) OVER (
                PARTITION BY snapshot_id, facility_id ORDER BY fiscal_start, fiscal_end
                ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
            ) AS prior_end
            FROM analytics.v_current_fiscal
        ) AS periods
        WHERE fiscal_start <= prior_end
    ) THEN
        RAISE EXCEPTION 'An overlapping interval reached the fiscal fact';
    END IF;
    IF EXISTS (
        SELECT 1
        FROM analytics.fact_hospital_fiscal AS f
        JOIN staging.cost_report AS s USING (snapshot_id, input_id, source_record_number)
        JOIN analytics.dim_period AS p ON p.period_id = f.period_id
        WHERE s.row_status <> 'usable' OR p.period_kind <> 'fiscal'
           OR (f.facility_id, f.report_record_number, p.period_start, p.period_end)
               IS DISTINCT FROM (s.facility_id, s.report_record_number, s.fiscal_start, s.fiscal_end)
    ) THEN
        RAISE EXCEPTION 'A fiscal fact changed its staged keys, dates or filing lineage';
    END IF;
    IF EXISTS (
        SELECT 1
        FROM analytics.fact_hospital_quality AS f
        JOIN staging.hospital_quality AS s USING (snapshot_id, input_id, source_record_number)
        JOIN analytics.dim_period AS p ON p.period_id = f.period_id
        WHERE s.row_status <> 'usable' OR p.period_kind <> 'quality'
           OR (f.facility_id, f.measure_id, p.period_start, p.period_end, f.score, f.score_status, f.sample_count)
               IS DISTINCT FROM (s.facility_id, s.measure_id, s.window_start, s.window_end,
                                 s.score, s.score_status, s.sample_count)
    ) THEN
        RAISE EXCEPTION 'A quality fact changed its staged grain, periods or published score';
    END IF;
END;
$test$;
