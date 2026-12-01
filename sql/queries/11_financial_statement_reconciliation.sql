-- How often does the CMS-reported Worksheet G-3 income differ from reported revenue less operating expense?
WITH checks AS (
    SELECT fiscal_end_year, state_code,
           reported_patient_service_income - (net_patient_revenue - operating_expenses) AS residual_usd
    FROM analytics.v_current_fiscal
)
SELECT fiscal_end_year, state_code, COUNT(*) AS cost_reports,
       COUNT(residual_usd) AS comparable_g3_components,
       COUNT(*) FILTER (WHERE residual_usd IS NULL) AS missing_g3_components,
       COUNT(*) FILTER (WHERE ABS(residual_usd) <= 1) AS within_one_dollar,
       COUNT(*) FILTER (WHERE ABS(residual_usd) > 1) AS outside_one_dollar,
       MAX(ABS(residual_usd)) AS max_absolute_residual_usd
FROM checks
GROUP BY fiscal_end_year, state_code
ORDER BY fiscal_end_year, outside_one_dollar DESC, state_code;
