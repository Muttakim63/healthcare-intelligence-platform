select i.snapshot_id, i.input_id, i.source_name, i.input_key, i.dataset_id,
       i.source_version, i.catalog_year, i.published_on, i.modified_on, i.extracted_at,
       i.expected_rows, i.reporting_period
from {{ source('warehouse_meta', 'snapshot_input') }} as i
join {{ ref('stg_warehouse_snapshot') }} using (snapshot_id)
