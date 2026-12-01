-- Which states and territories report strong or weak patient-service economics?
WITH annual AS (
    SELECT f.*, g.state_code AS reported_state
    FROM analytics.v_current_annual_fiscal AS f
    LEFT JOIN analytics.dim_geography AS g ON g.state_code = f.state_code
),
state_totals AS (
    SELECT fiscal_end_year, reported_state, COUNT(*) AS hospital_periods,
           COUNT(net_patient_revenue) AS revenue_reporters, SUM(net_patient_revenue) AS reported_revenue_usd,
           COUNT(*) FILTER (WHERE margin_eligible) AS margin_eligible_hospitals,
           COUNT(*) FILTER (WHERE margin_eligible AND patient_service_income < 0) AS loss_hospitals,
           SUM(patient_service_income) FILTER (WHERE margin_eligible) AS paired_patient_service_income_usd,
           SUM(net_patient_revenue) FILTER (WHERE margin_eligible) AS paired_revenue_usd
    FROM annual
    GROUP BY fiscal_end_year, reported_state
)
SELECT *, paired_patient_service_income_usd / NULLIF(paired_revenue_usd, 0) AS weighted_patient_service_margin
FROM state_totals
ORDER BY fiscal_end_year, reported_state NULLS LAST;
