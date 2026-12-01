-- A selective lookup on a CMS identifier known to be present in the pinned snapshot.
EXPLAIN (ANALYZE, BUFFERS, SETTINGS)
SELECT f.facility_id, p.period_start, p.period_end, f.net_patient_revenue
FROM analytics.fact_hospital_fiscal AS f
JOIN analytics.dim_period AS p USING (period_id, period_kind)
WHERE f.snapshot_id = (SELECT snapshot_id FROM meta.active_snapshot)
  AND f.facility_id = '010001'
ORDER BY p.period_end;
