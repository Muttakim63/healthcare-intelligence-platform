-- Where do hospitals report high bed-day use, and how much capacity data is usable?
WITH classified AS (
    SELECT f.*,
           CASE
               WHEN inpatient_days IS NULL OR available_bed_days IS NULL THEN 'missing'
               WHEN available_bed_days = 0 THEN 'zero_capacity'
               WHEN inpatient_days > available_bed_days THEN 'above_capacity'
               ELSE 'eligible'
           END AS availability_status
    FROM analytics.v_current_annual_fiscal AS f
)
SELECT fiscal_end_year, state_code, COUNT(*) AS hospital_periods,
       COUNT(*) FILTER (WHERE availability_status = 'missing') AS missing_capacity_components,
       COUNT(*) FILTER (WHERE availability_status = 'zero_capacity') AS zero_capacity_reports,
       COUNT(*) FILTER (WHERE availability_status = 'above_capacity') AS above_capacity_reports,
       COUNT(*) FILTER (WHERE occupancy_eligible) AS occupancy_eligible_hospitals,
       SUM(inpatient_days) FILTER (WHERE occupancy_eligible) AS paired_inpatient_days,
       SUM(available_bed_days) FILTER (WHERE occupancy_eligible) AS paired_available_bed_days,
       SUM(inpatient_days) FILTER (WHERE occupancy_eligible)
           / NULLIF(SUM(available_bed_days) FILTER (WHERE occupancy_eligible), 0) AS weighted_bed_occupancy
FROM classified
GROUP BY fiscal_end_year, state_code
ORDER BY fiscal_end_year, weighted_bed_occupancy DESC NULLS LAST, state_code;
