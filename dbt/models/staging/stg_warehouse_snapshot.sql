{{ config(materialized='table') }}

-- Capture the warehouse pointer once per build so downstream models share a release.
select s.snapshot_id, s.snapshot_sha256, s.manifest_run_id,
       s.first_catalog_year, s.last_catalog_year, s.created_at, a.activated_at
from {{ source('warehouse_meta', 'active_snapshot') }} as a
join {{ source('warehouse_meta', 'snapshot') }} as s using (snapshot_id)
where exists (
    select 1
    from {{ source('warehouse_meta', 'snapshot_input') }} as i
    where i.snapshot_id = s.snapshot_id
)
