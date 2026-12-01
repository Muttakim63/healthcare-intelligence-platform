select f.*, h.facility_name, h.hospital_type, h.roster_published_on,
       p.net_patient_revenue as prior_contiguous_revenue,
       case when p.net_patient_revenue > 0 and f.net_patient_revenue is not null
            then (f.net_patient_revenue - p.net_patient_revenue) / p.net_patient_revenue
       end as revenue_yoy_fraction
from {{ ref('int_annual_fiscal_periods') }} as a
join {{ ref('fct_hospital_financial') }} as f using (snapshot_id, facility_id, period_id)
join {{ ref('dim_hospital') }} as h using (snapshot_id, facility_id)
left join {{ ref('fct_hospital_financial') }} as p
    on p.snapshot_id = a.snapshot_id and p.facility_id = a.facility_id and p.period_id = a.prior_period_id
    and a.prior_end_year = a.fiscal_end_year - 1 and a.prior_fiscal_end + 1 = a.fiscal_start
