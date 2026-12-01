with fiscal as (
    select snapshot_id, facility_id, count(*) as fiscal_periods
    from {{ ref('fct_hospital_financial') }}
    group by snapshot_id, facility_id
), quality as (
    select snapshot_id, facility_id, count(*) as quality_observations, count(score) as numeric_observations,
           count(*) filter (where fiscal_alignment = 'exact_window') as exact_quality_observations
    from {{ ref('int_supported_quality_alignment') }}
    group by snapshot_id, facility_id
)
select h.*, coalesce(f.fiscal_periods, 0) as fiscal_periods,
       coalesce(q.quality_observations, 0) as quality_observations,
       coalesce(q.numeric_observations, 0) as numeric_observations,
       coalesce(q.exact_quality_observations, 0) as exact_quality_observations,
       case
           when f.facility_id is not null and q.facility_id is not null then 'finance_and_quality'
           when f.facility_id is not null then 'finance_only'
           when q.facility_id is not null then 'quality_only'
           else 'outside_both_fact_cohorts'
       end as fact_coverage
from {{ ref('dim_hospital') }} as h
left join fiscal as f using (snapshot_id, facility_id)
left join quality as q using (snapshot_id, facility_id)
