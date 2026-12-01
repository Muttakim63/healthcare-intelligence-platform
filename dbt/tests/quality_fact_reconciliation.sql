with expected as (
    select snapshot_id, input_id, source_record_number, facility_id, measure_id, window_start, window_end,
           score, score_status, sample_count, footnote, suppression_footnote
    from {{ ref('stg_hospital_quality') }}
    where row_status = 'usable'
      and measure_id in (select measure_id from {{ source('warehouse_analytics', 'dim_quality_measure') }})
), actual as (
    select snapshot_id, input_id, source_record_number, facility_id, measure_id, window_start, window_end,
           score, score_status, sample_count, footnote, suppression_footnote
    from {{ ref('fct_hospital_quality') }}
)
{{ reconcile_rows('expected', 'actual') }}
