-- How far is each numeric facility score from its peer median in the exact same quality window?
WITH numeric_scores AS (
    SELECT q.measure_id, q.period_id, q.window_start, q.window_end, q.score_unit, q.facility_id,
           h.facility_name, COALESCE(h.hospital_type, 'Unclassified') AS hospital_type,
           q.score, q.sample_count
    FROM analytics.v_current_quality AS q
    JOIN analytics.v_current_hospital AS h USING (snapshot_id, facility_id)
    WHERE q.score_status = 'reported_numeric'
),
peers AS (
    SELECT measure_id, period_id, hospital_type, COUNT(*) AS numeric_peer_count,
           PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY score) AS median_facility_score
    FROM numeric_scores
    GROUP BY measure_id, period_id, hospital_type
)
SELECT n.measure_id, n.window_start, n.window_end, n.score_unit, n.hospital_type,
       n.facility_id, n.facility_name, n.score, n.sample_count,
       p.numeric_peer_count, p.median_facility_score,
       n.score - p.median_facility_score::numeric AS difference_from_facility_median
FROM numeric_scores AS n
JOIN peers AS p USING (measure_id, period_id, hospital_type)
ORDER BY n.measure_id, n.window_start, n.hospital_type, difference_from_facility_median DESC, n.facility_id;
