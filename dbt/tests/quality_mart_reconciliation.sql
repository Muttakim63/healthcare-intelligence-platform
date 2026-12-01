with expected as (
    select snapshot_id, facility_id, measure_id, period_id, window_start, window_end, score, score_status
    from {{ ref('fct_hospital_quality') }}
), actual as (
    select snapshot_id, facility_id, measure_id, period_id, window_start, window_end, score, score_status
    from {{ ref('quality_measure_comparison') }}
)
{{ reconcile_rows('expected', 'actual') }}
