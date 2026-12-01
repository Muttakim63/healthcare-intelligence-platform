with expected as (
    select snapshot_id, input_id, source_record_number, facility_id, fiscal_start, fiscal_end,
           beds, inpatient_days, available_bed_days, all_class_discharges, total_costs
    from {{ ref('stg_cost_report') }}
    where row_status = 'usable'
), actual as (
    select snapshot_id, input_id, source_record_number, facility_id, fiscal_start, fiscal_end,
           beds, inpatient_days, available_bed_days, all_class_discharges, total_costs
    from {{ ref('fct_hospital_utilization') }}
)
{{ reconcile_rows('expected', 'actual') }}
