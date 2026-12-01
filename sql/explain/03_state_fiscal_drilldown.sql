-- A state/territory filter over all selected fiscal periods, without applying a planner hint.
EXPLAIN (ANALYZE, BUFFERS, SETTINGS)
SELECT p.end_year, COUNT(*) AS periods, SUM(f.net_patient_revenue) AS reported_revenue
FROM analytics.fact_hospital_fiscal AS f
JOIN analytics.dim_period AS p USING (period_id, period_kind)
WHERE f.snapshot_id = (SELECT snapshot_id FROM meta.active_snapshot)
  AND f.state_code = 'AK'
GROUP BY p.end_year;
