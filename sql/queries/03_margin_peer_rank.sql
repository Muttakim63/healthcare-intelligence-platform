-- Which hospitals have the lowest eligible patient-service margins among their roster peers?
WITH peers AS (
    SELECT f.fiscal_end_year, f.facility_id, f.fiscal_start, f.fiscal_end, h.facility_name,
           COALESCE(h.hospital_type, 'Unclassified') AS hospital_type,
           f.net_patient_revenue, f.patient_service_operating_margin
    FROM analytics.v_current_annual_fiscal AS f
    JOIN analytics.v_current_hospital AS h USING (snapshot_id, facility_id)
    WHERE f.margin_eligible
)
SELECT *, RANK() OVER (
           PARTITION BY fiscal_end_year, hospital_type ORDER BY patient_service_operating_margin
       ) AS lowest_margin_rank,
       COUNT(*) OVER (PARTITION BY fiscal_end_year, hospital_type) AS eligible_peer_count
FROM peers
ORDER BY fiscal_end_year, hospital_type, lowest_margin_rank, facility_id;
