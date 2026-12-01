select q.*,
       case
           when not exists (
               select 1 from {{ ref('int_fiscal_periods') }} as f
               where f.snapshot_id = q.snapshot_id and f.facility_id = q.facility_id
           ) then 'no_fiscal_facility'
           when exists (
               select 1 from {{ ref('int_fiscal_periods') }} as f
               where f.snapshot_id = q.snapshot_id and f.facility_id = q.facility_id
                 and f.fiscal_start = q.window_start and f.fiscal_end = q.window_end
           ) then 'exact_window'
           when exists (
               select 1 from {{ ref('int_fiscal_periods') }} as f
               where f.snapshot_id = q.snapshot_id and f.facility_id = q.facility_id
                 and f.fiscal_end_year = q.window_end_year
           ) then 'same_end_year_different_window'
           else 'different_end_year'
       end as fiscal_alignment
from {{ ref('fct_hospital_quality') }} as q
