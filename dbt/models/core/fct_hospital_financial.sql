select snapshot_id, facility_id, period_id, state_code, input_id, source_record_number,
       report_record_number, fiscal_start, fiscal_end, fiscal_end_year, period_days,
       net_patient_revenue, operating_expenses, reported_patient_service_income, net_income,
       total_costs, margin_eligible,
       case when margin_eligible then net_patient_revenue - operating_expenses end as patient_service_income,
       case when margin_eligible then (net_patient_revenue - operating_expenses) / net_patient_revenue
       end as patient_service_operating_margin,
       case when margin_eligible then net_patient_revenue end as margin_denominator_revenue
from {{ ref('int_fiscal_periods') }}
