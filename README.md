# Healthcare Operations & Financial Intelligence Platform

Hospital leaders need to see where financial pressure and high utilization occur together, whether the same facilities improved year over year, and which quality comparisons are supported by the reporting dates. This project turns public US CMS cost reports and Care Compare records into facility-level benchmarks, financial scenarios and six interactive Tableau dashboards.

[Open the live Tableau dashboard](https://public.tableau.com/views/HealthcareOperationsandFinancialIntelligence-DesktopRepair/ExecutiveOverview?:showVizHome=no) · [Executive case study](docs/EXECUTIVE_CASE_STUDY.md) · [Download the Tableau workbook](tableau/Healthcare%20Operations%20and%20Financial%20Intelligence.twbx)

## Results at a glance

| Management question | Verified finding |
| --- | --- |
| How much financial pressure did reporting hospitals face? | FY2024 had 5,788 qualifying annual filings and $1.44 trillion in reported net patient revenue. The weighted patient-service margin was **−2.49%** across 5,563 eligible hospitals. |
| Did comparable hospitals improve? | The median patient-service margin increased **1.43 percentage points** across 3,088 hospitals with adjacent filings and valid margins in both years. The 95% bootstrap interval was 1.20–1.66 points. |
| Where did capacity and ED performance move together? | FY2024 weighted occupancy was **67.00%**. Occupancy and OP-18b ED visit duration had Spearman **ρ = 0.645** among 670 hospitals with complete inputs and exact matching dates. |
| How exposed was the FY2024 cohort to higher expenses? | With revenue held flat, a hypothetical **3% expense increase** moved the patient-service margin from **−2.49% to −5.57%** for the same 5,563 eligible hospitals. |

Financial totals and weighted ratios use their own eligible inputs. The paired change and ED association use their own dated cohorts. [Full findings and figures](docs/FINANCIAL_AND_OPERATIONAL_FINDINGS.md) · [KPI definitions](docs/KPI_DICTIONARY.md) · [Statistical methods](docs/STATISTICAL_METHODS.md)

## Architecture and verified scale

| Stage | Implementation |
| --- | --- |
| CMS acquisition | A Python CLI resolves official CMS files, preserves original bytes with SHA-256 hashes, and writes manifests, data profiles and alignment diagnostics. |
| Warehouse | PostgreSQL and Psycopg load raw JSONB, typed staging and snapshot-scoped facts. Advanced SQL supplies 14 management queries, reconciliation and index plans. Docker Compose provides an optional local PostgreSQL setup. |
| Transformation | dbt Core builds 20 models spanning staging, intermediate logic, dimensions, facts and reporting marts. |
| Analysis | pandas and NumPy prepare cohorts. SciPy and statsmodels support rank tests, bootstrap intervals and expense modeling. Three Jupyter notebooks present the Python-generated outputs. |
| BI and delivery | Tableau Public serves six dashboards. The versioned Desktop workbook packages five Hyper extracts. pytest, SQL and dbt validate different layers. GitHub Actions runs repository checks on Python 3.11–3.13. |

The warehouse held **302,280 unique raw CMS records across two snapshots**. The pinned reporting snapshot used the 2023 and 2024 Hospital Provider Cost Report files and the August 14, 2025 Care Compare archive. The verified release had **9,656 fiscal facts**, **9,246 curated quality facts** and **9,098 annual scorecard rows** across fiscal end years 2023 and 2024. Recorded validation includes 138 dbt data tests, four PostgreSQL reconciliation scripts, 25 pytest tests and five smoke tests. [Architecture and grains](docs/ARCHITECTURE.md) · [Source inventory](docs/DATA_SOURCES.md) · [Validation evidence](docs/VALIDATION.md)

## Explore the Tableau Public workbook

| Dashboard | What you can investigate |
| --- | --- |
| Executive Overview | Review hospital counts, patient revenue, weighted margin and bed occupancy by fiscal end year and hospital type. |
| Financial Intelligence | Compare expenses, net income, state margins and contiguous year-over-year changes. Select a state to see its hospital filings. |
| Hospital Operations | Compare bed-tier occupancy and cost intensity. Narrow the beds-versus-discharges scatter by filing state. |
| Quality & Performance | Switch between ED visit duration (OP-18b) and leaving without being seen (OP-22). Inspect score status, exact-window coverage and the occupancy relationship. |
| Financial Scenarios | Adjust revenue and expense assumptions and examine the resulting margin, break-even requirement and 16-cell sensitivity grid. |
| Data Quality & Methodology | Check source counts, missingness, KPI eligibility and the dating rules behind the visuals. |

The public workbook opens without signing in. The 1.36 MB Desktop package includes the five verified extracts and opens without a warehouse connection. [Tableau Public](https://public.tableau.com/views/HealthcareOperationsandFinancialIntelligence-DesktopRepair/ExecutiveOverview?:showVizHome=no) · [Download the Desktop workbook](tableau/Healthcare%20Operations%20and%20Financial%20Intelligence.twbx) · [Rebuild and validation](tableau/README.md)

## Key limitations

- Fiscal end years include many closing dates, and the FY2023 and FY2024 reporting populations differ. Use contiguous filings for same-hospital trends.
- Public cost reports omit authoritative filing revision order. Care Compare attributes describe the roster release, and quality estimates depend on exact dates and reported numeric scores.
- Patient-service margin and reported net income cover different accounting items. All-service cost intensity uses inpatient activity as its denominator. Dollar results are nominal.
- ED and expense-model estimates are observational and conditional on the reporting cohort. The verified archive contains two compatible fiscal years, which support static planning sensitivities.

## Explore the analysis

- [Executive case study](docs/EXECUTIVE_CASE_STUDY.md) covers the business questions and their implications.
- [Financial and operational findings](docs/FINANCIAL_AND_OPERATIONAL_FINDINGS.md) reports the results, cohorts and six original figures.
- [Statistical methods](docs/STATISTICAL_METHODS.md) explains the tests, assumptions and archived-run provenance.
- [Jupyter notebooks](notebooks/) present the financial, utilization, quality and scenario results.
- [Validation evidence](docs/VALIDATION.md) records the tested release and workbook checks.

## Reproduce the project

Acquire the CMS files, load and activate a PostgreSQL snapshot, then build dbt against it. Carry that snapshot's manifest ID and the dbt schema prefix through the Python analysis and Tableau export. CMS revisions can change the results of a fresh acquisition. The published findings and packaged workbook document the original snapshot. [Archived-run reproduction](docs/STATISTICAL_METHODS.md)

### Ingest CMS data

```sh
python3 -m src.ingestion.cms acquire --start-year 2024
python3 -m src.ingestion.cms acquire --start-year 2023 --end-year 2024 --care-compare-release 2025-08-14
```

Acquisition writes preserved source artifacts and a manifest under `data/raw` and a coverage and validation report under `data/processed`. Use the manifest printed by the CLI to verify and regenerate the same reports offline with `python3 -m src.ingestion.cms replay --manifest PATH`. See the [ingestion runbook](docs/INGESTION.md) for output contracts and reconciliation rules.

### Local setup

Run from the repository root. The shell commands below target macOS, Linux or WSL. On Windows without WSL, activate the virtual environment with `.venv\Scripts\Activate.ps1` and use `python` in place of `python3`.

```sh
./scripts/smoke.sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[warehouse,analysis,test]'
python -m pytest
```

For an optional local PostgreSQL setup with Docker Compose v2:

```sh
cp -n .env.example .env
# Set POSTGRES_PASSWORD in .env before starting.
docker compose config --quiet
docker compose up -d --wait
docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\dn"'
```

Compose loads `.env` itself. For dbt, export matching connection settings in your shell. For defaults, only `DBT_ENV_SECRET_POSTGRES_PASSWORD` is required. In zsh or bash, run `read -r -s DBT_ENV_SECRET_POSTGRES_PASSWORD` and enter the same password, then run:

```sh
export DBT_ENV_SECRET_POSTGRES_PASSWORD
dbt debug --project-dir dbt --profiles-dir dbt
```

The SQL bootstrap runs on initial database volume creation. Inspect a local CMS CSV with `python -m src.ingestion.inspect_csv path/to/source.csv`.

### Load and query PostgreSQL

Configure the standard PostgreSQL environment variables or `DATABASE_URL` for your project database. Set `CMS_MANIFEST` to the completed manifest path printed by the acquisition step.

```sh
python -m src.warehouse init
python -m src.warehouse load --manifest "$CMS_MANIFEST"
python -m src.warehouse test
python -m src.warehouse query
```

The `query` command saves the analytical CSVs, plans and row counts under `data/processed/warehouse`. The [warehouse runbook](docs/WAREHOUSE.md) covers connection settings, snapshot selection and replay. The [management queries](sql/queries/) and [execution plan scripts](sql/explain/) are included.

### Build the dbt marts

With an active CMS snapshot loaded and PostgreSQL connection settings exported for dbt, run these commands from the repository root:

```sh
dbt debug --project-dir dbt --profiles-dir dbt
dbt build --project-dir dbt --profiles-dir dbt
dbt docs generate --project-dir dbt --profiles-dir dbt
```

See the [dbt runbook](docs/DBT.md) for release selection, reconciliation tests and reporting mart grains. The verified release and build results are summarized in the [validation evidence](docs/VALIDATION.md).

### Reproduce the financial and operational analysis

Use the two-year archived acquisition above and build dbt against that active snapshot. Configure the same PostgreSQL connection via `DATABASE_URL` or the `PG*` variables. Set `CMS_MANIFEST_RUN_ID` to the active `manifest_run_id`. On a fresh load this is the `run_id` in the new CMS manifest. Keep the same `DBT_TARGET_SCHEMA` used for dbt. [Active snapshot query](docs/WAREHOUSE.md#initialize-and-load)

```sh
export HEALTHCARE_ANALYSIS_RUN="$PWD/data/processed/phase5/reproduction"
python -m src.analysis --manifest-run-id "$CMS_MANIFEST_RUN_ID" \
  --schema-prefix "${DBT_TARGET_SCHEMA:-dbt_healthcare}" \
  --output-dir "$HEALTHCARE_ANALYSIS_RUN"
```

Choose a new output directory for each run. The CLI writes statistical tables, quality coverage, six charts and a reproducibility manifest. The three Jupyter notebooks use the same results to explore financial performance, utilization and quality, and paired changes and scenarios. The statistical methods document the verified manifest ID and input version limits. [Archived-run reproduction and statistical methods](docs/STATISTICAL_METHODS.md)

### Build a Tableau package

Use the same active manifest, dbt prefix and `HEALTHCARE_ANALYSIS_RUN` to build typed Hyper extracts and a packaged workbook. [Tableau build from the dbt marts](tableau/README.md#build-from-the-dbt-marts)

## Design and delivery

- [Warehouse architecture](docs/ARCHITECTURE.md) and [ERD](docs/ERD.md)
- [Architecture decisions](docs/DECISIONS.md)
- [CMS source inventory](docs/DATA_SOURCES.md)
- [KPI dictionary](docs/KPI_DICTIONARY.md)
