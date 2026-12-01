select snapshot_id, facility_id, period_id, fiscal_start, fiscal_end, fiscal_end_year,
       lag(period_id) over hospital_timeline as prior_period_id,
       lag(fiscal_end_year) over hospital_timeline as prior_end_year,
       lag(fiscal_end) over hospital_timeline as prior_fiscal_end
from {{ ref('int_fiscal_periods') }}
where period_days between 350 and 380 and annual_candidate_count = 1
window hospital_timeline as (partition by snapshot_id, facility_id order by fiscal_end_year)
