-- Which facilities have missing financial, quality or roster coverage?
WITH finance_by_hospital AS (
    SELECT snapshot_id, facility_id, COUNT(*) AS fiscal_periods
    FROM analytics.v_current_fiscal GROUP BY snapshot_id, facility_id
),
quality_by_hospital AS (
    SELECT snapshot_id, facility_id, COUNT(*) AS quality_windows, COUNT(score) AS numeric_scores
    FROM analytics.v_current_quality GROUP BY snapshot_id, facility_id
),
fact_presence AS (
    SELECT snapshot_id, facility_id, f.fiscal_periods, q.quality_windows, q.numeric_scores
    FROM finance_by_hospital AS f
    FULL JOIN quality_by_hospital AS q USING (snapshot_id, facility_id)
),
classified AS (
    SELECT h.has_roster, h.hospital_type,
           CASE
               WHEN p.fiscal_periods IS NOT NULL AND p.quality_windows IS NOT NULL THEN 'finance_and_quality'
               WHEN p.fiscal_periods IS NOT NULL THEN 'finance_only'
               WHEN p.quality_windows IS NOT NULL THEN 'quality_only'
               ELSE 'outside_both_fact_cohorts'
           END AS fact_coverage,
           p.fiscal_periods, p.quality_windows, p.numeric_scores
    FROM analytics.v_current_hospital AS h
    LEFT JOIN fact_presence AS p USING (snapshot_id, facility_id)
)
SELECT has_roster, fact_coverage, COUNT(*) AS facilities,
       COUNT(*) FILTER (WHERE hospital_type IS NULL) AS facilities_without_type,
       COALESCE(SUM(fiscal_periods), 0) AS fiscal_periods,
       COALESCE(SUM(quality_windows), 0) AS quality_measure_windows,
       COALESCE(SUM(numeric_scores), 0) AS quality_numeric_scores
FROM classified
GROUP BY has_roster, fact_coverage
ORDER BY has_roster DESC, fact_coverage;
