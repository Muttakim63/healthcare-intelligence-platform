select f.snapshot_id, f.facility_id, f.period_id, f.fiscal_start, f.fiscal_end, f.fiscal_end_year,
       f.state_code, f.facility_name, f.hospital_type, f.roster_published_on,
       f.net_patient_revenue, f.operating_expenses, f.net_income, f.patient_service_income,
       f.margin_denominator_revenue, f.patient_service_operating_margin, f.revenue_yoy_fraction,
       u.beds, u.inpatient_days, u.available_bed_days, u.all_class_discharges,
       u.bed_occupancy, u.occupancy_status, u.occupancy_inpatient_days, u.occupancy_available_bed_days,
       q22.score as op22_fraction, coalesce(q22.score_status, 'no_exact_window') as op22_status,
       q18.score as op18b_minutes, coalesce(q18.score_status, 'no_exact_window') as op18b_status
from {{ ref('hospital_financial_overview') }} as f
join {{ ref('utilization_trends') }} as u using (snapshot_id, facility_id, period_id)
left join {{ ref('fct_hospital_quality') }} as q22
    on q22.snapshot_id = f.snapshot_id and q22.facility_id = f.facility_id
    and q22.window_start = f.fiscal_start and q22.window_end = f.fiscal_end and q22.measure_id = 'OP_22'
left join {{ ref('fct_hospital_quality') }} as q18
    on q18.snapshot_id = f.snapshot_id and q18.facility_id = f.facility_id
    and q18.window_start = f.fiscal_start and q18.window_end = f.fiscal_end and q18.measure_id = 'OP_18B'
