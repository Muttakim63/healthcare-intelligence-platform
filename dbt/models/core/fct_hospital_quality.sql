select q.snapshot_id, q.facility_id, q.period_id, q.measure_id, q.state_code,
       q.input_id, q.source_record_number, p.period_start as window_start,
       p.period_end as window_end, p.end_year as window_end_year,
       q.score, q.score_status, q.sample_count, q.suppression_footnote, q.footnote
from {{ source('warehouse_analytics', 'fact_hospital_quality') }} as q
join {{ ref('stg_warehouse_snapshot') }} using (snapshot_id)
join {{ ref('dim_reporting_period') }} as p on q.period_id = p.period_id and p.period_kind = 'quality'
