select measure_id, measure_name, score_unit, better_direction
from {{ source('warehouse_analytics', 'dim_quality_measure') }}
