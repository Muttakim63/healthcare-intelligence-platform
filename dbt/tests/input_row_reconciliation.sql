with coverage as (
    select snapshot_id, input_id, sum(typed_rows) as dbt_rows
    from {{ ref('warehouse_input_coverage') }}
    group by snapshot_id, input_id
)
select i.snapshot_id, i.input_id, i.input_key, i.expected_rows,
       r.raw_rows, r.staged_rows, c.dbt_rows, r.eligible_fact_rows, r.fact_rows
from {{ ref('stg_warehouse_inputs') }} as i
left join {{ source('warehouse_meta', 'v_input_reconciliation') }} as r using (snapshot_id, input_id)
left join coverage as c using (snapshot_id, input_id)
where i.expected_rows is distinct from r.raw_rows
   or i.expected_rows is distinct from r.staged_rows
   or i.expected_rows is distinct from c.dbt_rows
   or r.eligible_fact_rows is distinct from r.fact_rows
