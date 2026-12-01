with actual as (
    select s.snapshot_id, s.facility_id, s.fiscal_start, s.fiscal_end, a.measure_id, a.score, a.score_status
    from {{ ref('hospital_operations_scorecard') }} as s
    cross join lateral (
        values ('OP_22', s.op22_fraction, s.op22_status), ('OP_18B', s.op18b_minutes, s.op18b_status)
    ) as a(measure_id, score, score_status)
)
select a.*
from actual as a
left join {{ ref('stg_hospital_quality') }} as q
    on q.snapshot_id = a.snapshot_id and q.facility_id = a.facility_id
    and q.measure_id = a.measure_id and q.window_start = a.fiscal_start and q.window_end = a.fiscal_end
    and q.row_status = 'usable'
where a.score is distinct from q.score
   or a.score_status is distinct from coalesce(q.score_status, 'no_exact_window')
