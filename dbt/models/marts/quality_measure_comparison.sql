with observations as (
    select q.*, h.facility_name, h.hospital_type, h.roster_published_on
    from {{ ref('int_supported_quality_alignment') }} as q
    join {{ ref('dim_hospital') }} as h using (snapshot_id, facility_id)
), cohorts as (
    select snapshot_id, measure_id, period_id, hospital_type,
           count(*) as observed_facility_count,
           count(score) as numeric_facility_count,
           percentile_cont(0.5) within group (order by score::double precision) as median_facility_score
    from observations
    group by snapshot_id, measure_id, period_id, hospital_type
)
select o.*, m.measure_name, m.score_unit, m.better_direction,
       c.observed_facility_count, c.numeric_facility_count, c.median_facility_score,
       o.score - c.median_facility_score::numeric as difference_from_facility_median
from observations as o
join cohorts as c on c.snapshot_id = o.snapshot_id and c.measure_id = o.measure_id
    and c.period_id = o.period_id and c.hospital_type is not distinct from o.hospital_type
join {{ ref('dim_quality_measure') }} as m on m.measure_id = o.measure_id
