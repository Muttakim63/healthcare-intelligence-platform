-- How do two adjacent full fiscal periods look together for revenue and margin?
WITH rolling AS (
    SELECT facility_id, fiscal_start, fiscal_end, fiscal_end_year,
           LAG(fiscal_end) OVER frame AS previous_end,
           LAG(fiscal_end_year) OVER frame AS previous_end_year,
           COUNT(net_patient_revenue) OVER frame AS reported_revenue_periods,
           COUNT(*) FILTER (WHERE margin_eligible) OVER frame AS margin_eligible_periods,
           SUM(net_patient_revenue) OVER frame AS two_period_revenue,
           SUM(patient_service_income) FILTER (WHERE margin_eligible) OVER frame AS paired_two_period_income,
           SUM(net_patient_revenue) FILTER (WHERE margin_eligible) OVER frame AS paired_two_period_revenue
    FROM analytics.v_current_annual_fiscal
    WINDOW frame AS (
        PARTITION BY facility_id ORDER BY fiscal_end ROWS BETWEEN 1 PRECEDING AND CURRENT ROW
    )
)
SELECT facility_id, fiscal_end_year, fiscal_end, previous_end, reported_revenue_periods,
       CASE WHEN reported_revenue_periods = 2 THEN two_period_revenue END AS rolling_two_period_revenue_usd,
       margin_eligible_periods,
       CASE WHEN margin_eligible_periods = 2
            THEN paired_two_period_income / NULLIF(paired_two_period_revenue, 0)
       END AS rolling_two_period_weighted_margin
FROM rolling
WHERE fiscal_start = previous_end + 1 AND fiscal_end_year = previous_end_year + 1
ORDER BY fiscal_end_year, facility_id;
