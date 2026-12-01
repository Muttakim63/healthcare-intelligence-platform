-- A selective numeric fraction lookup within the active OP-22 measurement window.
EXPLAIN (ANALYZE, BUFFERS, SETTINGS)
SELECT q.facility_id, q.score
FROM analytics.fact_hospital_quality AS q
WHERE q.snapshot_id = (SELECT snapshot_id FROM meta.active_snapshot)
  AND q.measure_id = 'OP_22'
  AND q.period_id = (
      SELECT q0.period_id
      FROM analytics.v_current_quality AS q0
      WHERE q0.measure_id = 'OP_22'
      ORDER BY q0.window_end DESC, q0.window_start DESC
      LIMIT 1
  )
  AND q.score_status = 'reported_numeric' AND q.score >= 0.08
ORDER BY q.score;
