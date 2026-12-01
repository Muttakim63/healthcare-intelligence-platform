select p.period_id, p.period_kind, p.period_start, p.period_end, p.end_year, p.inclusive_days
from {{ source('warehouse_analytics', 'dim_period') }} as p
where exists (
    select 1 from {{ ref('int_fiscal_periods') }} as f where f.period_id = p.period_id
) or exists (
    select 1
    from {{ source('warehouse_analytics', 'fact_hospital_quality') }} as q
    join {{ ref('stg_warehouse_snapshot') }} using (snapshot_id)
    where q.period_id = p.period_id
)
