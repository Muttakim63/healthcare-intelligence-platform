# Warehouse and dbt ERD

```mermaid
erDiagram
    WAREHOUSE_SNAPSHOT ||--o{ WAREHOUSE_INPUT : registers
    WAREHOUSE_SNAPSHOT ||--o{ WAREHOUSE_HOSPITAL : versions
    WAREHOUSE_INPUT ||--o{ TYPED_SOURCE_ROW : contains
    TYPED_SOURCE_ROW ||--o| CURATED_FACT_ROW : retains
    WAREHOUSE_HOSPITAL ||--o{ CURATED_FACT_ROW : identifies
    WAREHOUSE_PERIOD ||--o{ CURATED_FACT_ROW : dates
    DIM_HOSPITAL ||--o{ FCT_HOSPITAL_FINANCIAL : filters
    DIM_HOSPITAL ||--o{ FCT_HOSPITAL_UTILIZATION : filters
    DIM_HOSPITAL ||--o{ FCT_HOSPITAL_QUALITY : filters
    DIM_REPORTING_PERIOD ||--o{ FCT_HOSPITAL_FINANCIAL : fiscal_role
    DIM_REPORTING_PERIOD ||--o{ FCT_HOSPITAL_UTILIZATION : fiscal_role
    DIM_REPORTING_PERIOD ||--o{ FCT_HOSPITAL_QUALITY : quality_role
    DIM_QUALITY_MEASURE ||--o{ FCT_HOSPITAL_QUALITY : defines

    DIM_HOSPITAL {
        text facility_id PK
        bigint snapshot_id
        date roster_published_on
    }
    DIM_REPORTING_PERIOD {
        bigint period_id PK
        text period_kind
        date period_start
        date period_end
    }
    DIM_QUALITY_MEASURE {
        text measure_id PK
        text score_unit
        text better_direction
    }
    FCT_HOSPITAL_FINANCIAL {
        bigint snapshot_id PK
        text facility_id PK
        bigint period_id PK
        bigint input_id
        int source_record_number
    }
    FCT_HOSPITAL_UTILIZATION {
        bigint snapshot_id PK
        text facility_id PK
        bigint period_id PK
        bigint input_id
        int source_record_number
    }
    FCT_HOSPITAL_QUALITY {
        bigint snapshot_id PK
        text facility_id PK
        bigint period_id PK
        text measure_id PK
        bigint input_id
        int source_record_number
    }
```

The top half summarizes the warehouse's snapshot-scoped physical keys. The dbt portion shows logical relationships verified by tests. `dim_hospital.facility_id` is unique in a single published release. If exporting multiple releases, scope the hospital key by `snapshot_id`. Keep the fiscal and quality period roles distinct in reporting. The business marts are presentation tables and do not require fact-to-fact relationships.
