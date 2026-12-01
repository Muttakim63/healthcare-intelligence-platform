with fact_periods as (
    select snapshot_id, facility_id, period_id, 'fiscal' as role, fiscal_start as start_date,
           fiscal_end as end_date, fiscal_end_year as end_year, period_days as duration
    from {{ ref('fct_hospital_financial') }}
    union all
    select snapshot_id, facility_id, period_id, 'fiscal', fiscal_start, fiscal_end, fiscal_end_year, period_days
    from {{ ref('fct_hospital_utilization') }}
    union all
    select snapshot_id, facility_id, period_id, 'quality', window_start, window_end, window_end_year,
           window_end - window_start + 1
    from {{ ref('fct_hospital_quality') }}
)
select f.*
from fact_periods as f
left join {{ ref('dim_reporting_period') }} as p using (period_id)
left join {{ ref('dim_hospital') }} as h using (snapshot_id, facility_id)
where h.facility_id is null
   or p.period_id is null or f.role is distinct from p.period_kind
   or f.start_date is null or f.end_date is null or f.start_date > f.end_date
   or f.start_date is distinct from p.period_start or f.end_date is distinct from p.period_end
   or f.end_year is distinct from extract(year from f.end_date)::integer
   or f.duration is distinct from (f.end_date - f.start_date + 1)
