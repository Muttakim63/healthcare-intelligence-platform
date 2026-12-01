# Warehouse architecture

```mermaid
flowchart LR
    CMS[CMS public releases] --> Files[Hash-verified files and manifests]
    Files --> Audit[Source profiles and alignment diagnostics]
    Files --> Raw[PostgreSQL raw source records]
    Raw --> Stage[Typed snapshot-scoped staging]
    Stage --> Analytics[PostgreSQL star schema]
    Analytics --> SQL[SQL analyses and execution plans]
    Analytics --> dbt[dbt dimensions and facts]
    Stage --> dbt
    dbt --> Marts[Management marts]
    Marts --> Analysis[Python analysis and Jupyter notebooks]
    Marts --> BI[Tableau Hyper extracts and Tableau Public]
    Analysis --> BI
```

The PostgreSQL warehouse is implemented for the three verified hospital sources. dbt builds into isolated target schemas from one captured, immutable warehouse release.

| Layer | Implemented contract |
| --- | --- |
| Files | One copy per original-byte SHA-256. Acquisition manifests identify downloads, dictionary versions, archive members and coverage. |
| `raw` | `cms_input` identifies each data-bearing file or member and records its header order. The `cost_report`, `hospital_reference` and `hospital_quality` partitions retain one row per input and logical record number with original CMS headers and string values in JSONB. |
| `meta` | `snapshot` and `snapshot_input` pin input versions for each load. `ingestion_run` records every attempt and its outcome. `active_snapshot` switches the analytical views atomically. Reconciliation compares expected, raw, typed and fact counts. |
| `staging` | Each typed table preserves one row per warehouse snapshot, raw input and logical record number. A source record and its snapshot-input registration are mandatory foreign keys. The ingestion identifier, date, suppression and duplicate rules provide the row status. |
| `analytics` | Dimension and fact keys constrain the analytical grain. Current views select one explicit snapshot and calculate ratios from source measures. |

## Star schema and grains

| Table | Grain, source and meaning |
| --- | --- |
| `analytics.dim_hospital` | One valid six-character facility ID per warehouse snapshot. Roster type, ownership, state and city describe the selected reference snapshot. A display name can fall back to an observed fiscal or quality record, with its source identified. Facts preserve their own reported state. |
| `analytics.dim_geography` | One reported state or territory code, observed across loaded sources. Missing or unusable codes remain null. |
| `analytics.dim_period` | One period role and exact inclusive start/end date pair. A fiscal interval and a quality interval with identical boundaries have distinct keys. Actual end year and duration are derived. |
| `analytics.dim_quality_measure` | One curated CMS measure ID with its display label, unit and interpretation direction. The first scope is OP-18b (minutes) and OP-22 (fraction). |
| `analytics.fact_hospital_fiscal` | One selected cost-report filing per **warehouse snapshot × facility ID × exact fiscal start and end dates**. Finance, bed capacity and utilization originate in the same filing. Both components can be analyzed from one fact row. Includes in-scope partial periods. |
| `analytics.fact_hospital_quality` | One published observation per **warehouse snapshot × facility ID × curated measure ID × exact measurement start and end dates**. Keeps score status, sample and footnote alongside reported values. The raw and staging layers include all downloaded measures. |

The archived baseline has 6,109 distinct filing records in each cost-report file, 5,381 unique roster IDs, and 117,933 unique quality facility/measure/window keys across 26 measure IDs. The two cost-report files contain 82 facility/end-year groups with multiple distinct fiscal intervals. The archive aligns OP-22 to calendar 2023 and OP-18b to October 2023–September 2024. See the [verified source counts](VALIDATION.md).

Both fact tables carry input/record lineage to their typed stage and original raw values. Composite associations enforce snapshot-scoped hospital keys and the matching period role. No facts link directly. Location from the fiscal or quality row supports grouping at its reported geography. A roster match describes the roster publication date.

## Period alignment and aggregation

Full-length peers use exactly one candidate of 350–380 inclusive days per hospital and actual fiscal end year. The filing fact retains other accepted intervals. Year-over-year and two-period rolling calculations also require end years one year apart and a next start exactly one day after the prior end. A time gap is a coverage condition.

Quality windows remain separate from financial periods. Query 10 uses exact CCN/date predicates and a semijoin for one measure so each eligible financial record contributes once. Query 13 reduces both facts to one row per facility before comparing coverage. Aggregated margins, cost intensity and occupancy use paired component sums. A quality peer median describes reporting facilities within one measure and exact window.

## dbt presentation layer

The dbt staging layer captures the active release and exposes input provenance and typed records. Intermediate models apply KPI eligibility, annual cohort selection, and exact-window alignment. Materialized dimensional tables and facts retain warehouse identifiers and lineage. Business marts publish annual hospital finances and utilization, exact-window quality comparisons, and an operations scorecard. Two coverage marts expose input dispositions and unmatched facilities. See the [ERD](ERD.md) and [dbt runbook](DBT.md).

## Analysis and Tableau delivery

Python reads the pinned dbt release for the statistical analysis and Jupyter notebooks. The Tableau generator uses the dbt marts and analysis outputs from that release to package five Hyper extracts. The public workbook presents six dashboards without a live database connection. [Analysis methods](STATISTICAL_METHODS.md) · [Tableau workbook and validation](../tableau/README.md)

[Warehouse runbook](WAREHOUSE.md) · [KPI dictionary](KPI_DICTIONARY.md) · [Management SQL queries](../sql/queries/)
