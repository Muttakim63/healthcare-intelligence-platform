select u.*, h.facility_name, h.hospital_type, h.roster_published_on,
       p.bed_occupancy as prior_contiguous_bed_occupancy,
       u.bed_occupancy - p.bed_occupancy as occupancy_change_fraction
from {{ ref('int_annual_fiscal_periods') }} as a
join {{ ref('fct_hospital_utilization') }} as u using (snapshot_id, facility_id, period_id)
join {{ ref('dim_hospital') }} as h using (snapshot_id, facility_id)
left join {{ ref('fct_hospital_utilization') }} as p
    on p.snapshot_id = a.snapshot_id and p.facility_id = a.facility_id and p.period_id = a.prior_period_id
    and a.prior_end_year = a.fiscal_end_year - 1 and a.prior_fiscal_end + 1 = a.fiscal_start
