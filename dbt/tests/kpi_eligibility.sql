select 'financial' as fact, snapshot_id, facility_id, period_id
from {{ ref('fct_hospital_financial') }}
where margin_eligible is distinct from coalesce(net_patient_revenue > 0 and operating_expenses >= 0, false)
   or margin_denominator_revenue is distinct from case when margin_eligible then net_patient_revenue end
   or patient_service_income is distinct from case when margin_eligible then net_patient_revenue - operating_expenses end
   or patient_service_operating_margin is distinct from patient_service_income / nullif(margin_denominator_revenue, 0)
union all
select 'utilization', snapshot_id, facility_id, period_id
from {{ ref('fct_hospital_utilization') }}
where occupancy_eligible is distinct from (occupancy_status = 'eligible')
   or occupancy_eligible is distinct from coalesce(available_bed_days > 0 and inpatient_days between 0 and available_bed_days, false)
   or occupancy_inpatient_days is distinct from case when occupancy_eligible then inpatient_days end
   or occupancy_available_bed_days is distinct from case when occupancy_eligible then available_bed_days end
   or bed_occupancy is distinct from occupancy_inpatient_days / nullif(occupancy_available_bed_days, 0)
union all
select 'quality', snapshot_id, facility_id, period_id
from {{ ref('fct_hospital_quality') }}
where (score is not null) <> (score_status = 'reported_numeric')
   or score < 0 or (measure_id = 'OP_22' and score > 1)
