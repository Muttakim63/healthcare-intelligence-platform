-- How does all-service cost intensity vary across quartiles of fiscal hospital peers?
WITH hospital_intensity AS (
    SELECT f.*, COALESCE(h.hospital_type, 'Unclassified') AS hospital_type,
           NTILE(4) OVER (
               PARTITION BY f.fiscal_end_year, COALESCE(h.hospital_type, 'Unclassified')
               ORDER BY f.total_cost_per_inpatient_day, f.facility_id
           ) AS cost_per_day_quartile
    FROM analytics.v_current_annual_fiscal AS f
    JOIN analytics.v_current_hospital AS h USING (snapshot_id, facility_id)
    WHERE f.cost_per_day_eligible
)
SELECT fiscal_end_year, hospital_type, cost_per_day_quartile, COUNT(*) AS day_eligible_hospitals,
       COUNT(*) FILTER (WHERE cost_per_discharge_eligible) AS discharge_eligible_hospitals,
       MIN(total_cost_per_inpatient_day) AS min_hospital_cost_per_day_usd,
       MAX(total_cost_per_inpatient_day) AS max_hospital_cost_per_day_usd,
       SUM(total_costs) / NULLIF(SUM(inpatient_days), 0) AS all_service_cost_per_inpatient_day_usd,
       SUM(total_costs) FILTER (WHERE cost_per_discharge_eligible)
           / NULLIF(SUM(all_class_discharges) FILTER (WHERE cost_per_discharge_eligible), 0)
           AS all_service_cost_per_inpatient_discharge_usd
FROM hospital_intensity
GROUP BY fiscal_end_year, hospital_type, cost_per_day_quartile
ORDER BY fiscal_end_year, hospital_type, cost_per_day_quartile;
