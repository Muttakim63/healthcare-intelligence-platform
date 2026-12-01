-- Which hospitals experienced changes between contiguous full-length fiscal periods?
WITH series AS (
    SELECT facility_id, fiscal_start, fiscal_end, fiscal_end_year, net_patient_revenue, net_income,
           LAG(fiscal_end) OVER history AS previous_end,
           LAG(fiscal_end_year) OVER history AS previous_end_year,
           LAG(net_patient_revenue) OVER history AS previous_revenue,
           LAG(net_income) OVER history AS previous_net_income
    FROM analytics.v_current_annual_fiscal
    WINDOW history AS (PARTITION BY facility_id ORDER BY fiscal_end)
)
SELECT s.facility_id, h.facility_name, s.fiscal_start, s.fiscal_end, s.previous_end,
       s.previous_revenue, s.net_patient_revenue,
       s.net_patient_revenue - s.previous_revenue AS revenue_change_usd,
       CASE WHEN s.previous_revenue > 0
            THEN (s.net_patient_revenue - s.previous_revenue) / s.previous_revenue
       END AS revenue_change_fraction,
       s.net_income - s.previous_net_income AS net_income_change_usd
FROM series AS s
JOIN analytics.v_current_hospital AS h USING (facility_id)
WHERE s.fiscal_start = s.previous_end + 1
  AND s.fiscal_end_year = s.previous_end_year + 1
ORDER BY s.fiscal_end, revenue_change_usd NULLS LAST, s.facility_id;
