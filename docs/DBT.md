# dbt Core runbook

## Build against a loaded warehouse

Use PostgreSQL 16+ with the repository warehouse schemas and an active, successfully loaded CMS snapshot. The dbt role needs read access to `meta`, `staging` and `analytics` and permission to create the dbt output schemas. Use the warehouse loader to activate the intended release before building. See the [warehouse runbook](WAREHOUSE.md).

From the repository root, activate the virtual environment with the `warehouse` dependencies installed. Export `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, and `POSTGRES_USER` as needed, plus `DBT_ENV_SECRET_POSTGRES_PASSWORD` from your local credential store or shell session.

```sh
dbt debug --project-dir dbt --profiles-dir dbt
dbt build --project-dir dbt --profiles-dir dbt
dbt docs generate --project-dir dbt --profiles-dir dbt
```

The default target writes to `dbt_healthcare_staging`, `dbt_healthcare_intermediate`, `dbt_healthcare_core`, and `dbt_healthcare_marts`. Override the prefix with `DBT_TARGET_SCHEMA` when developing or validating in parallel. Serialize builds that share a prefix. The build captures the active pointer in a single staging table and selects from immutable source rows using that captured ID. Run the full build after activation. Once it succeeds, regenerate the analysis and Tableau extracts with the same release. dbt replaces relations one at a time, so a failed or concurrent build can expose mixed results to readers.

The empty-snapshot test blocks dependent models when no active release is available. The generated catalog and manifest are in `dbt/target`. The `loaded_at_field` metadata distinguishes artifact retrieval (`extracted_at`), warehouse commit (`created_at`) and analysis selection (`activated_at`). Archived releases are intentionally pinned and this project has no freshness SLA. Consequently no sources are scheduled for threshold-based `dbt source freshness` checks. See `warehouse_input_coverage` for per-input publication date, version, retrieval time and the typed reporting period.

Staging and intermediate models are views except for the captured pointer. Dimensions, facts, and reporting marts are rebuilt as tables on each build. A release can add, revise, remove, or reclassify a filing or roster row and can replace the entire active set. Retaining previous rows incrementally would require explicit delete and activation semantics. The warehouse already retains immutable versions, source lineage, and roster attributes by release. File publication and acquisition dates cannot establish filing revision order or a hospital attribute's effective date. These are the reasons to use full builds and the existing release history here.

## Model grains and interpretation

| Relation | Grain and purpose |
| --- | --- |
| `dim_hospital` | One CCN in the selected release. Usable roster attributes describe that roster's vintage. |
| `dim_reporting_period` | One exact start/end pair per role. Equal fiscal and quality dates still have distinct period keys. |
| `dim_quality_measure` | One curated measure definition, unit and performance direction. |
| `fct_hospital_financial`, `fct_hospital_utilization` | One row per CCN and exact fiscal interval in each table. Financial and utilization values come from the same accepted filing. |
| `fct_hospital_quality` | One CCN, supported measure and exact measurement window. Nonnumeric status and suppression details are preserved. |
| `hospital_financial_overview` | One CCN and fiscal end year for the annual cohort, with contiguous-year revenue change. |
| `utilization_trends` | The same annual cohort, with occupancy eligibility, paired bed days and contiguous-year occupancy change. |
| `quality_measure_comparison` | All curated observations with an unweighted facility median for the same measure, exact window and roster type. The count includes the subject if numeric. Missing type forms its own cohort. |
| `hospital_operations_scorecard` | The annual fiscal cohort with OP-22 and OP-18b attached individually when CCN and both window boundaries match. Score status distinguishes a missing match from an exact nonnumeric observation. |
| `hospital_source_coverage` | One CCN with roster presence and accepted fiscal, curated quality, and exact-window counts. |
| `warehouse_input_coverage` | One input and typed row disposition, with unresolved CCN counts. Expected manifest rows repeat across dispositions. |

The warehouse normalizes CCN as uppercase six-character text and preserves leading zeros. Names are labels. Usable roster attributes come from the selected roster row, and a fiscal or quality name can serve as the display label. The facts retain their own reported state, which may differ from roster geography. Invalid identifiers remain in typed coverage, and a CCN without a usable roster remains in the dimension if observed by another source.

Annual marts select exactly one accepted 350–380 day fiscal interval per CCN and actual fiscal end year. Exact-period facts also retain accepted partial periods. The warehouse excludes overlapping filings upstream and exposes their dispositions in input coverage. If multiple accepted full-length candidates remain, the affected hospital-year is excluded from annual marts. Prior-year metrics require adjacent end years and the earlier period's end immediately preceding the later period's start. Quality same-year and different-year matches are coverage signals. They never populate scorecard scores. Hospital presence and window alignment are separate diagnostic populations.

## Reconciliation and reporting

The dbt tests compare typed, raw, manifest and curated counts per input. Bidirectional `EXCEPT ALL` checks compare fiscal and quality facts to eligible staging records, including lineage and source values. Annual marts reconcile back to an independently derived eligible cohort. Quality comparison reconciles one output per fact, and scorecard checks compare exact-window scores and statuses directly to typed quality records. Duplicate-grain failures identify output keys with unexpected multiplication. Reporting-period checks verify role, boundaries and derived fields. Each of these checks is blocking.

The following queries expose coverage and support an analyst's aggregate review. Replace the schema prefix if you override `DBT_TARGET_SCHEMA`.

```sql
select has_roster, fact_coverage, count(*) as hospitals
from dbt_healthcare_marts.hospital_source_coverage
group by has_roster, fact_coverage
order by has_roster desc, fact_coverage;

select measure_id, fiscal_alignment, count(*) as observations
from dbt_healthcare_marts.quality_measure_comparison
group by measure_id, fiscal_alignment
order by measure_id, fiscal_alignment;

select source_name, input_key, row_status, typed_rows, unresolved_identifier_rows
from dbt_healthcare_marts.warehouse_input_coverage
order by source_name, input_key, row_status;

select fiscal_end_year, count(*) as hospitals,
       sum(net_patient_revenue) as net_patient_revenue,
       sum(patient_service_income) / nullif(sum(margin_denominator_revenue), 0) as weighted_margin,
       sum(occupancy_inpatient_days) / nullif(sum(occupancy_available_bed_days), 0) as weighted_occupancy,
       count(*) filter (where op22_status = 'no_exact_window') as no_exact_op22,
       count(*) filter (where op18b_status = 'no_exact_window') as no_exact_op18b
from dbt_healthcare_marts.hospital_operations_scorecard
group by fiscal_end_year
order by fiscal_end_year;
```

Use paired component sums for occupancy and margin. Treat beds as a capacity level, and avoid summing across time. Use the quality median only within its measure and exact window. Never sum or average precomputed cohort medians, percentages, or the repeated cohort counts across observations. [Tableau build](../tableau/README.md#build-from-the-dbt-marts)
