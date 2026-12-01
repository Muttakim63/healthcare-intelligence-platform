{% test unique_grain(model, columns) %}
select {{ columns | join(', ') }}, count(*) as record_count
from {{ model }}
group by {{ columns | join(', ') }}
having count(*) > 1
{% endtest %}
