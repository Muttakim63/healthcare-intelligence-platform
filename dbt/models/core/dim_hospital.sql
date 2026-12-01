select h.snapshot_id, h.facility_id, h.facility_name, h.display_name_source,
       h.roster_state_code, h.roster_city, h.hospital_type, h.ownership,
       h.roster_published_on, h.has_roster
from {{ source('warehouse_analytics', 'dim_hospital') }} as h
join {{ ref('stg_warehouse_snapshot') }} using (snapshot_id)
