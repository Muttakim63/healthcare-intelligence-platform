# KPI dictionary

The PostgreSQL financial and utilization metrics use CMS-2552-10 components from the same selected fiscal filing. Dollar measures are nominal USD. The warehouse stores component values, and the analytical views calculate hospital-level ratios when their source inputs meet the eligibility rules. [CMS Hospital Provider Cost Report dictionary](https://data.cms.gov/sites/default/files/2024-03/9756088d-5280-4090-80b9-449d31ef25a3/Cost%20Report%20Data%20Dictionary%20Update.pdf)

| KPI | Calculation and source | Aggregation and exclusions |
| --- | --- | --- |
| Net patient revenue | G-3 line 3, column 1 | Sum distinct, comparable fiscal periods. Report the number of reporting records. |
| Reported operating expenses | G-3 line 4, column 1 | Sum reported values within one annual end-year cohort, with its own reporting count. Signed source values remain auditable. The margin cohort requires nonnegative expenses. |
| Patient-service operating margin | (Net patient revenue − operating expenses) ÷ net patient revenue. G-3 lines 3 and 4, column 1 | Require positive patient revenue and reported nonnegative expense. For a cohort, divide the sum of paired income by the sum of the same rows' revenue. G-3 line 5 is a reported cross-check. The measure covers patient services. |
| Net income | G-3 line 29, column 1 | Sum distinct comparable fiscal periods. Signed losses and reported zeros are retained. |
| Patient revenue year-over-year change | Current NPR − previous NPR. For relative change divide by previous NPR when positive | Compare consecutive full-length fiscal end years with contiguous intervals and both components present. |
| Two-period weighted patient-service operating margin | Sum of patient-service income for two periods ÷ sum of their paired net patient revenue | Both consecutive full-length intervals must be contiguous and margin-eligible. |
| Reported total hospital cost | C Part I line 202, column 3 | Sum distinct comparable fiscal periods. This is the all-service cost numerator for the intensity metrics. |
| All-service cost per inpatient day | Reported total hospital cost ÷ S-3 Part I line 14, column 8 inpatient days | Require nonnegative cost and positive reported days. Exclude days exceeding reported available bed days when availability is known. Use paired sums for groups. Includes all-service cost in the numerator and inpatient volume in the denominator, so this measures financial intensity. |
| All-service cost per inpatient discharge | Reported total hospital cost ÷ S-3 Part I line 14, column 15 discharges | Require nonnegative cost and positive reported all-class discharges. Use paired sums for groups. The numerator includes services outside inpatient care and gives an intensity measure. |
| Period-end beds | S-3 Part I line 14, column 2 | Snapshot count. Sum across facilities with one selected row per CCN on a common fiscal end date. |
| Reported bed occupancy | S-3 Part I line 14, column 8 inpatient days ÷ column 3 available bed days | Require both values and positive available days. Use a ratio of paired sums. Flag inpatient days above capacity and exclude those rows from the rate. |
| Reported all-class discharges | S-3 Part I line 14, column 15 | Sum selected comparable facility periods. Preserve the all-class reporting scope. |
| ED visit duration (OP-18b) | CMS facility median in minutes for the eligible discharged ED cohort | Show the reported facility score for one exact window or an explicitly labeled median of facility scores. |
| Left without being seen (OP-22) | CMS facility score divided by 100 to represent a fraction, following a 0–100 bounds check | Show the facility score or a median of facilities for the same window. The hospital sample count describes coverage. |
| Numeric ED quality coverage | Numeric scores ÷ published facility/measure/window observations in the cohort | Suppressed, unavailable, inapplicable and invalid values contribute to their own coverage counts. |

The cost report contains total hospital costs, inpatient days and discharges. A measured inpatient-only cost allocation would require a separately supported numerator. Negative or extreme source values remain auditable even when excluded from a KPI. Suppressed quality values remain null for measurement calculations. [Care Compare measure definitions](https://data.cms.gov/provider-data/topics/hospitals/timely-effective-care/) · [CMS footnote crosswalk](https://data.cms.gov/provider-data/dataset/y9us-9xdf)

## Analytical measures

| Measure | Calculation | Eligible population |
| --- | --- | --- |
| Same-hospital revenue or expense growth | (Current − prior) ÷ prior | One contiguous transition per CCN and end year. Prior must be positive and current must be reported and nonnegative. |
| Same-hospital margin or occupancy change | Current eligible rate − prior eligible rate, displayed in percentage points | Same contiguous periods, with valid source inputs for both rates in both periods. |
| Peer median and interquartile range | Median and 25th/75th percentiles of eligible facility values | For the combined peer, use archived hospital type and fixed bed tiers of 1–49, 50–149, 150–299 and 300+. Require at least 25 eligible facilities per metric. |
| Exact-window ED numeric match rate | Number of numeric quality observations ÷ number of selected annual fiscal filings with exactly the measure's start and end dates | One record per CCN and measure/window. Preserve published suppression and unavailable statuses separately. This denominator is the fiscal window cohort. |
| Observed scenario basis and hypothetical margin | Let `R` and `E` be actual paired net patient revenue and expenses. Under shocks `r` and `e`, margin is `(R(1+r) − E(1+e)) ÷ R(1+r)` | Fixed latest-year margin-eligible cohort and nominal USD. The zero-shock cell is the observed weighted margin. Scenario shifts describe assumptions and use no forecast estimates. |

[Statistical methods and uncertainty](STATISTICAL_METHODS.md) · [Verified findings](FINANCIAL_AND_OPERATIONAL_FINDINGS.md)

[Warehouse grains](ARCHITECTURE.md) · [Executable management SQL](../sql/queries/)
