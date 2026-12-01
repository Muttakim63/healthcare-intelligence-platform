-- Which consecutive observed filings have gaps, partial periods or an annual follow-up?
WITH transitions AS (
    SELECT facility_id, report_record_number, fiscal_start, fiscal_end, period_days,
           LEAD(fiscal_start) OVER history AS next_start,
           LEAD(fiscal_end) OVER history AS next_end,
           LEAD(period_days) OVER history AS next_days
    FROM analytics.v_current_fiscal
    WINDOW history AS (PARTITION BY facility_id ORDER BY fiscal_start, fiscal_end)
)
SELECT facility_id, report_record_number, fiscal_start, fiscal_end, next_start, next_end,
       next_start - fiscal_end - 1 AS unobserved_days_between_filings,
       CASE
           WHEN next_start > fiscal_end + 1 THEN 'gap'
           WHEN period_days NOT BETWEEN 350 AND 380 OR next_days NOT BETWEEN 350 AND 380 THEN 'partial_or_extended'
           ELSE 'contiguous_full_length'
       END AS transition_status
FROM transitions
WHERE next_start IS NOT NULL
ORDER BY unobserved_days_between_filings DESC, facility_id, fiscal_end;
