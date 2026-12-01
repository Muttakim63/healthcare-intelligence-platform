with eligible as (
    select *, extract(year from fiscal_end)::integer as end_year,
           count(*) over (partition by snapshot_id, facility_id, extract(year from fiscal_end)) as candidates
    from {{ ref('stg_cost_report') }}
    where row_status = 'usable' and fiscal_end - fiscal_start + 1 between 350 and 380
), expected as (
    -- Emit one control row for each independently populated mart at the eligible filing grain.
    select label.mart, snapshot_id, facility_id, fiscal_start, fiscal_end, end_year,
           case when label.mart <> 'utilization' then net_patient_revenue end as revenue,
           case when label.mart <> 'utilization' then operating_expenses end as expenses,
           case when label.mart <> 'finance' then inpatient_days end as inpatient_days,
           case when label.mart <> 'finance' then available_bed_days end as available_bed_days,
           case when label.mart <> 'finance' then all_class_discharges end as all_class_discharges
    from eligible
    cross join (values ('finance'), ('utilization'), ('scorecard')) as label(mart)
    where candidates = 1
), actual as (
    select 'finance' as mart, snapshot_id, facility_id, fiscal_start, fiscal_end, fiscal_end_year,
           net_patient_revenue, operating_expenses, null::numeric, null::numeric, null::numeric
    from {{ ref('hospital_financial_overview') }}
    union all
    select 'utilization', snapshot_id, facility_id, fiscal_start, fiscal_end, fiscal_end_year,
           null, null, inpatient_days, available_bed_days, all_class_discharges
    from {{ ref('utilization_trends') }}
    union all
    select 'scorecard', snapshot_id, facility_id, fiscal_start, fiscal_end, fiscal_end_year,
           net_patient_revenue, operating_expenses, inpatient_days, available_bed_days, all_class_discharges
    from {{ ref('hospital_operations_scorecard') }}
)
{{ reconcile_rows('expected', 'actual') }}
