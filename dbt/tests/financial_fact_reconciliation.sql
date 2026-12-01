with expected as (
    select snapshot_id, input_id, source_record_number, facility_id, fiscal_start, fiscal_end,
           net_patient_revenue, operating_expenses, reported_patient_service_income, net_income, total_costs
    from {{ ref('stg_cost_report') }}
    where row_status = 'usable'
), actual as (
    select snapshot_id, input_id, source_record_number, facility_id, fiscal_start, fiscal_end,
           net_patient_revenue, operating_expenses, reported_patient_service_income, net_income, total_costs
    from {{ ref('fct_hospital_financial') }}
)
{{ reconcile_rows('expected', 'actual') }}
