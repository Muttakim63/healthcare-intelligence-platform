-- For cost reports covering an OP-22 window exactly, how much finance coverage has a numeric quality score?
WITH op22_windows AS (
    SELECT DISTINCT window_start, window_end
    FROM analytics.v_current_quality
    WHERE measure_id = 'OP_22'
),
finance_scope AS (
    SELECT f.*, EXISTS (
               SELECT 1
               FROM analytics.v_current_quality AS q
               WHERE q.facility_id = f.facility_id AND q.measure_id = 'OP_22'
                 AND q.window_start = f.fiscal_start AND q.window_end = f.fiscal_end
           ) AS quality_row_exists,
           EXISTS (
               SELECT 1
               FROM analytics.v_current_quality AS q
               WHERE q.facility_id = f.facility_id AND q.measure_id = 'OP_22'
                 AND q.window_start = f.fiscal_start AND q.window_end = f.fiscal_end
                 AND q.score_status = 'reported_numeric'
           ) AS quality_score_exists
    FROM analytics.v_current_fiscal AS f
    JOIN op22_windows AS w ON w.window_start = f.fiscal_start AND w.window_end = f.fiscal_end
)
SELECT fiscal_start, fiscal_end, state_code, COUNT(*) AS finance_periods_in_window,
       COUNT(*) FILTER (WHERE quality_row_exists) AS exact_quality_rows,
       COUNT(*) FILTER (WHERE quality_score_exists) AS exact_numeric_scores,
       COUNT(net_patient_revenue) FILTER (WHERE quality_score_exists) AS matched_revenue_reporters,
       SUM(net_patient_revenue) AS all_reported_revenue_usd,
       SUM(net_patient_revenue) FILTER (WHERE quality_score_exists) AS revenue_with_exact_numeric_score_usd
FROM finance_scope
GROUP BY fiscal_start, fiscal_end, state_code
ORDER BY fiscal_start, state_code;
