with staging_rows as (
    select snapshot_id, input_id, row_status, facility_id from {{ ref('stg_cost_report') }}
    union all
    select snapshot_id, input_id, row_status, facility_id from {{ ref('stg_hospital_reference') }}
    union all
    select snapshot_id, input_id, row_status, facility_id from {{ ref('stg_hospital_quality') }}
), status_counts as (
    select snapshot_id, input_id, row_status, count(*) as typed_rows,
           count(*) filter (where facility_id is null) as unresolved_identifier_rows
    from staging_rows
    group by snapshot_id, input_id, row_status
)
select i.*, c.row_status, coalesce(c.typed_rows, 0) as typed_rows,
       coalesce(c.unresolved_identifier_rows, 0) as unresolved_identifier_rows
from {{ ref('stg_warehouse_inputs') }} as i
left join status_counts as c using (snapshot_id, input_id)
