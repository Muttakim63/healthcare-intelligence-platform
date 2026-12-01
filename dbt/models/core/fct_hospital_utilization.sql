select snapshot_id, facility_id, period_id, state_code, input_id, source_record_number,
       fiscal_start, fiscal_end, fiscal_end_year, period_days,
       beds, inpatient_days, available_bed_days, all_class_discharges, total_costs,
       occupancy_eligible, cost_per_day_eligible, cost_per_discharge_eligible,
       case
           when inpatient_days is null or available_bed_days is null then 'missing'
           when available_bed_days = 0 then 'zero_capacity'
           when inpatient_days > available_bed_days then 'above_capacity'
           else 'eligible'
       end as occupancy_status,
       case when occupancy_eligible then inpatient_days end as occupancy_inpatient_days,
       case when occupancy_eligible then available_bed_days end as occupancy_available_bed_days,
       case when occupancy_eligible then inpatient_days / available_bed_days end as bed_occupancy,
       case when cost_per_day_eligible then total_costs / inpatient_days end as total_cost_per_inpatient_day,
       case when cost_per_discharge_eligible then total_costs / all_class_discharges
       end as total_cost_per_inpatient_discharge
from {{ ref('int_fiscal_periods') }}
