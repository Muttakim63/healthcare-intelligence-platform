with periods as (
    select f.*, p.period_start as fiscal_start, p.period_end as fiscal_end,
           p.end_year as fiscal_end_year, p.inclusive_days as period_days,
           coalesce(f.net_patient_revenue > 0 and f.operating_expenses >= 0, false) as margin_eligible,
           coalesce(f.available_bed_days > 0 and f.inpatient_days between 0 and f.available_bed_days,
                    false) as occupancy_eligible,
           coalesce(f.total_costs >= 0 and f.inpatient_days > 0
                    and (f.available_bed_days is null or f.inpatient_days <= f.available_bed_days),
                    false) as cost_per_day_eligible,
           coalesce(f.total_costs >= 0 and f.all_class_discharges > 0, false) as cost_per_discharge_eligible
    from {{ source('warehouse_analytics', 'fact_hospital_fiscal') }} as f
    join {{ ref('stg_warehouse_snapshot') }} using (snapshot_id)
    join {{ source('warehouse_analytics', 'dim_period') }} as p using (period_id, period_kind)
)
select periods.*,
       count(*) filter (where period_days between 350 and 380)
           over (partition by snapshot_id, facility_id, fiscal_end_year) as annual_candidate_count
from periods
