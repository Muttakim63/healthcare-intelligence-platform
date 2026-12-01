select r.*
from {{ source('warehouse_staging', 'hospital_quality') }} as r
join {{ ref('stg_warehouse_inputs') }} as i using (snapshot_id, input_id)
