-- Where is reported ED quality coverage thin, and which availability states explain it?
SELECT measure_id, window_start, window_end, state_code,
       COUNT(*) AS measure_rows,
       COUNT(score) AS numeric_score_rows,
       COUNT(*) FILTER (WHERE score_status = 'suppressed') AS suppressed_rows,
       COUNT(*) FILTER (WHERE score_status = 'unavailable') AS unavailable_rows,
       COUNT(*) FILTER (WHERE score_status = 'not_applicable') AS inapplicable_rows,
       COUNT(*) FILTER (WHERE score_status IN ('invalid', 'reported_text')) AS other_nonnumeric_rows,
       COUNT(*) FILTER (WHERE score IS NOT NULL AND suppression_footnote) AS numeric_rows_with_suppression_footnote,
       COUNT(score)::numeric / NULLIF(COUNT(*), 0) AS numeric_coverage_fraction
FROM analytics.v_current_quality
GROUP BY measure_id, window_start, window_end, state_code
ORDER BY measure_id, window_start, numeric_coverage_fraction, state_code;
