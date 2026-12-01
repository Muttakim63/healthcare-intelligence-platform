{% macro reconcile_rows(expected, actual) %}
(
    select 'missing_or_changed' as discrepancy, expected.*
    from {{ expected }} as expected
    except all
    select 'missing_or_changed', actual.* from {{ actual }} as actual
)
union all
(
    select 'extra_or_changed' as discrepancy, actual.*
    from {{ actual }} as actual
    except all
    select 'extra_or_changed', expected.* from {{ expected }} as expected
)
{% endmacro %}
