select 'Expected one loaded active snapshot with registered inputs' as failure
where (select count(*) from {{ ref('stg_warehouse_snapshot') }}) <> 1
