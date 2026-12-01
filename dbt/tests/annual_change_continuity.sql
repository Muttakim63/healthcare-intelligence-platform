select 'financial' as mart, c.snapshot_id, c.facility_id, c.fiscal_end_year
from {{ ref('hospital_financial_overview') }} as c
left join {{ ref('hospital_financial_overview') }} as p
    on p.snapshot_id = c.snapshot_id and p.facility_id = c.facility_id
    and p.fiscal_end_year = c.fiscal_end_year - 1 and p.fiscal_end + 1 = c.fiscal_start
where c.prior_contiguous_revenue is distinct from p.net_patient_revenue
   or c.revenue_yoy_fraction is distinct from case when p.net_patient_revenue > 0
          then (c.net_patient_revenue - p.net_patient_revenue) / p.net_patient_revenue end
union all
select 'utilization', c.snapshot_id, c.facility_id, c.fiscal_end_year
from {{ ref('utilization_trends') }} as c
left join {{ ref('utilization_trends') }} as p
    on p.snapshot_id = c.snapshot_id and p.facility_id = c.facility_id
    and p.fiscal_end_year = c.fiscal_end_year - 1 and p.fiscal_end + 1 = c.fiscal_start
where c.prior_contiguous_bed_occupancy is distinct from p.bed_occupancy
   or c.occupancy_change_fraction is distinct from c.bed_occupancy - p.bed_occupancy
