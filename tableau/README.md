# Tableau Public workbook

The 1,355,602-byte workbook packages five public CMS Hyper extracts and opens without a PostgreSQL connection. Its SHA-256 matches the package tested in Tableau Public Desktop 2026.3.2 for Apple silicon. That session rendered all six dashboards and queried their 27 worksheets. [Download the workbook](Healthcare%20Operations%20and%20Financial%20Intelligence.twbx) · [Desktop validation](desktop-validation.json)

The hosted Executive Overview previously loaded without signing in and displayed all six dashboard tabs. To reproduce the overall FY2024 figures, select FY2024 and All types. The packaged workbook opens with All types selected. [Open on Tableau Public](https://public.tableau.com/views/HealthcareOperationsandFinancialIntelligence-DesktopRepair/ExecutiveOverview?:showVizHome=no)

## Workbook structure and verification

The generator uses native Tableau worksheet, dashboard and datasource structures, including worksheet identifiers, parameter controls and a state-to-hospital filter action. It verifies references and package members and checks a schema projection against Tableau's published 2026.3.0 XSD. A separate Tableau Desktop session verified opening, rendering and representative controls. [Tableau XSD validation scope](https://github.com/tableau/tableau-document-schemas#validating-a-twb) · [Packaged workbooks](https://help.tableau.com/current/pro/desktop/en-us/save_savework_packagedworkbooks.htm)

## Dashboard views and controls

| View | Native worksheets and Desktop checks |
| --- | --- |
| Executive Overview | Cards for reporting hospitals, patient revenue, weighted margin and weighted occupancy. Hospital type and fiscal end-year controls filter the selected cohort. The fiscal-year comparison shows both years and follows hospital type. |
| Financial Intelligence | Operating expense and net income cards, state margin bars, median contiguous change, and a hospital detail table. Selecting Utah narrowed the detail table to 54 filings. Clearing the bar selection restored 5,788 filings. |
| Hospital Operations | Weighted occupancy by bed tier, all-service cost intensity by hospital type, and a bed count versus discharge-volume scatter. The single-state parameter is populated from the extract and applies to the scatter. Alaska reduced it from 5,688 marks to 24, and the reset restored the full cohort. Fiscal year and hospital type also apply. |
| Quality & Performance | Published, numeric and exact-match count cards, score status and date alignment bars, and an occupancy versus ED score scatter. The ED selector switches between the two exact measurement windows. Tooltip fields include the window, score unit and hospital. |
| Financial Scenarios | A 16-cell margin sensitivity grid, observed basis, selected hypothetical margin and break-even revenue requirement. Revenue and expense controls update the calculated cards. The observed basis and the full grid remain fixed. |
| Data Quality & Methodology | Source record counts, margin and occupancy eligibility, exact-window quality availability and the cohort definitions. |

The dashboards use fixed 1,280 × 900 desktop layouts. Navigate with the dashboard tabs or the **Window** menu. Smaller authoring viewports may require vertical scrolling. The workbook includes six parameters and 22 calculated fields. Weighted rates use paired component sums. Scenario calculations use the single observed basis record. [KPI dictionary](../docs/KPI_DICTIONARY.md) · [Financial and operational findings](../docs/FINANCIAL_AND_OPERATIONAL_FINDINGS.md)

## Extracts and verification

| Embedded source | Rows | Grain |
| --- | ---: | --- |
| `annual.hyper` | 9,098 | One CCN and actual fiscal end year, with exact dates and separate reported and eligible KPI components. |
| `quality.hyper` | 9,246 | One CCN, measure and exact measurement interval. Finance and occupancy fields populate only for exact annual matches. |
| `scenario_grid.hyper` | 16 | One revenue and expense assumption pair. The zero-shock observation is labeled as the observed basis. |
| `scenario_basis.hyper` | 1 | The FY2024 margin-eligible hospital cohort's observed paired revenue and expense. |
| `coverage.hyper` | 17 | One coverage topic, cohort and disposition. Counts have topic-specific denominators. |

All extracts use the same CMS manifest as the statistical analysis. Annual fiscal, quality and scenario data stay in separate Tableau sources. The build compares annual component sums and exact quality counts to the native PostgreSQL views, checks the analysis input hashes and scenarios, then verifies the package member hashes. Use `.hyper` as the typed source. When inspecting the CSVs in tools with automatic type inference, explicitly set `Facility CCN` to text.

| Reconciled measure | FY2023 | FY2024 |
| --- | ---: | ---: |
| Annual filings | 3,310 | 5,788 |
| Reported net patient revenue | $769,245,957,430 | $1,439,593,007,818 |
| Revenue-weighted patient-service margin | −2.922300% | −2.493248% |
| Weighted bed occupancy | 65.361148% | 67.004610% |
| Weighted all-service cost per inpatient day | $6,098.20 | $6,205.88 |
| Weighted all-service cost per discharge | $33,474.88 | $35,527.97 |

The controls also cover reported operating expenses, net income and discharge volumes for both years, 3,181 contiguous annual transitions, and 1,470 annual rows with leading-zero CCNs. Independent SQL on the final package matched **777 exact OP-18b observations with 677 numeric scores**, and **1,808 exact OP-22 observations with 1,477 numeric scores**. The matched occupancy scatters have 670 and 1,469 complete pairs, respectively. All sixteen scenario margins matched the paired cohort basis. [Final extract reconciliation](extract-reconciliation.json)

## Build from the dbt marts

From the repository root, use the PostgreSQL connection, active CMS manifest ID, dbt schema prefix and fresh analysis output from the main README. The generator builds a package from those marts and outputs. Choose a new output directory. [Analysis setup](../README.md#reproduce-the-financial-and-operational-analysis)

```sh
python -m pip install -e '.[warehouse,analysis,tableau,test]'
tableau_schema_dir="$(mktemp -d)"
curl -fL --max-time 60 \
  'https://raw.githubusercontent.com/tableau/tableau-document-schemas/main/schemas/2026_3/twb_2026.3.0.xsd' \
  -o "$tableau_schema_dir/twb_2026.3.0.xsd"
python -m src.tableau \
  --manifest-run-id "$CMS_MANIFEST_RUN_ID" \
  --schema-prefix "${DBT_TARGET_SCHEMA:-dbt_healthcare}" \
  --phase5-run "$HEALTHCARE_ANALYSIS_RUN" \
  --xsd "$tableau_schema_dir/twb_2026.3.0.xsd" \
  --output-dir data/processed/tableau/reproduction
```

The CLI verifies the Tableau schema hash, checks the reconciled extracts and writes the package to the new directory. The resulting workbook contains public CMS facility observations and derived aggregates. [CMS data and reuse terms](../docs/DATA_SOURCES.md) · [Tableau Public extracts and visibility](https://help.tableau.com/current/pro/desktop/en-gb/public_faq.htm)

## Remaining Desktop check

The Tableau tooltip editor confirmed that tooltips are enabled and their field bindings resolve for Financial Intelligence, Hospital Operations and Quality & Performance. On the repaired workbook, hover one hospital mark in each of those views and confirm the visible values. [Tableau tooltip behavior](https://help.tableau.com/current/pro/desktop/en-gb/viewparts_marks_markproperties.htm)

- **Financial Intelligence** · Fiscal start and end, net patient revenue and operating expense in the hospital detail table.
- **Hospital Operations** · Hospital and CCN, filing state and utilization values on a scatter point.
- **Quality & Performance** · Hospital and CCN, exact measurement window and score units on a scatter point.
