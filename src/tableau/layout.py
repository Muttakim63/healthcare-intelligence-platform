"""Native Tableau shelves, calculations, dashboard layout and default selections."""

from dataclasses import dataclass

from src.analysis.finance import BED_TIERS

from .datasets import DOLLARS, INTEGER, PERCENT, Field, measure

YEAR = "Select Fiscal End Year"
TYPE = "Select Hospital Type"
FILING_STATE = "Select Filing State"
ED = "Select ED Measure"
REVENUE_SHOCK = "Revenue Assumption"
EXPENSE_SHOCK = "Expense Assumption"
IN_YEAR = ("Fiscal Year Selection", "Include")
IN_TYPE = ("Hospital Type Selection", "Include")
IN_STATE = ("Filing State Selection", "Include")
IN_ED = ("ED Measure Selection", "Include")
FISCAL = (IN_YEAR, IN_TYPE)


@dataclass(frozen=True)
class Ref:
    name: str
    aggregation: str = "None"


@dataclass(frozen=True)
class Chart:
    name: str
    source: str
    mark: str
    columns: tuple[Ref, ...] = ()
    rows: tuple[Ref, ...] = ()
    detail: tuple[Ref, ...] = ()
    label: Ref | None = None
    color: Ref | None = None
    tooltip: tuple[Ref, ...] = ()
    filters: tuple[tuple[str, str], ...] = ()
    subtitle: str = ""
    sort_by_value: bool = False
    category_order: tuple[str, ...] = ()


@dataclass(frozen=True)
class Parameter:
    name: str
    values: tuple
    default: str | float
    kind: str = "string"


@dataclass(frozen=True)
class Tile:
    chart: Chart
    bounds: tuple[int, int, int, int]


@dataclass(frozen=True)
class Dashboard:
    name: str
    description: str
    tiles: tuple[Tile, ...]
    parameters: tuple[str, ...] = ()
    notes: tuple[tuple[tuple[int, int, int, int], str], ...] = ()


def parameters(context, extracts):
    annual = next(table for table in extracts if table.name == "annual")
    types = sorted(annual.rows["Hospital Type"].unique())
    filing_states = sorted(annual.rows["Filing State"].dropna().unique())
    return (
        Parameter(YEAR, tuple(context["valid_years"]), str(context["latest_year"])),
        Parameter(TYPE, ("All types", *types), "All types"),
        Parameter(FILING_STATE, ("All states", *filing_states), "All states"),
        Parameter(ED, ("OP-18b", "OP-22"), "OP-18b"),
        Parameter(REVENUE_SHOCK, (-0.02, 0.0, 0.02, 0.04), 0.0, "real"),
        Parameter(EXPENSE_SHOCK, (-0.03, 0.0, 0.03, 0.06), 0.03, "real"),
    )


def _param(name):
    return f"[Parameters].[{name}]"


def _paired(numerator, denominator):
    return f"IF SUM([{denominator}]) > 0 THEN SUM([{numerator}]) / SUM([{denominator}]) END"


def calculations():
    revenue = f"SUM([Basis Revenue]) * (1 + {_param(REVENUE_SHOCK)})"
    expense = f"SUM([Basis Expense]) * (1 + {_param(EXPENSE_SHOCK)})"
    return {
        "annual": (
            (Field(IN_YEAR[0]), f'IF [Fiscal End Year] = {_param(YEAR)} THEN "Include" ELSE "Exclude" END'),
            (Field(IN_TYPE[0]), f'IF {_param(TYPE)} = "All types" OR [Hospital Type] = {_param(TYPE)} THEN "Include" ELSE "Exclude" END'),
            (Field(IN_STATE[0]), f'IF {_param(FILING_STATE)} = "All states" OR [Filing State] = {_param(FILING_STATE)} THEN "Include" ELSE "Exclude" END'),
            (measure("Reporting Hospitals", INTEGER, "integer"), "COUNTD([Facility CCN])"),
            (measure("Margin-Eligible Hospitals", INTEGER, "integer"), "COUNT([Hospital Patient-Service Margin])"),
            (measure("Weighted Patient-Service Margin", PERCENT), _paired("Eligible Patient Service Income", "Eligible Margin Revenue")),
            (measure("Weighted Bed Occupancy", PERCENT), _paired("Eligible Inpatient Days", "Eligible Available Bed Days")),
            (measure("Weighted All-Service Cost per Inpatient Day", DOLLARS), _paired("Eligible Day Costs", "Eligible Cost Days")),
            (measure("Weighted All-Service Cost per Discharge", DOLLARS), _paired("Eligible Discharge Costs", "Eligible Cost Discharges")),
            (measure("Patient Revenue USD Billions", "n#,##0.00"), "SUM([Net Patient Revenue]) / 1000000000.0"),
            (measure("Operating Expenses USD Billions", "n#,##0.00"), "SUM([Operating Expenses]) / 1000000000.0"),
            (measure("Net Income USD Billions", "n#,##0.00"), "SUM([Reported Net Income]) / 1000000000.0"),
        ),
        "quality": (
            (Field(IN_ED[0]), f'IF [ED Measure] = {_param(ED)} THEN "Include" ELSE "Exclude" END'),
            (Field("Scatter Eligibility"), 'IF [Annual Window Alignment] = "Exact annual filing" AND [Quality Status] = "Reported numeric" AND NOT ISNULL([Matched Hospital Occupancy]) THEN "Include" ELSE "Exclude" END'),
            (Field("ED Score Unit"), 'IF [ED Measure] = "OP-22" THEN "percent" ELSE "minutes" END'),
            (measure("ED Score in Display Units", "n#,##0.0"), 'IF [ED Measure] = "OP-22" THEN 100 * [OP-22 Fraction] ELSE [OP-18b Minutes] END'),
            (measure("Published Facilities", INTEGER, "integer"), "COUNTD([Facility CCN])"),
            (measure("Published Numeric Scores", INTEGER, "integer"), 'SUM(IF [Quality Status] = "Reported numeric" THEN 1 ELSE 0 END)'),
            (measure("Exact Numeric Scores", INTEGER, "integer"), 'SUM(IF [Annual Window Alignment] = "Exact annual filing" AND [Quality Status] = "Reported numeric" THEN 1 ELSE 0 END)'),
        ),
        "scenario_basis": (
            (measure("Selected Hypothetical Margin", PERCENT), f"IF {revenue} > 0 THEN ({revenue} - {expense}) / ({revenue}) END"),
            (measure("Selected Margin Change pp", "n0.00"), "100 * ([Selected Hypothetical Margin] - MIN([Basis Margin]))"),
            (measure("Revenue Growth to Break Even", PERCENT), f"IF SUM([Basis Revenue]) > 0 THEN {expense} / SUM([Basis Revenue]) - 1 END"),
        ),
    }


def r(name, aggregation="None"):
    return Ref(name, aggregation)


def agg(name):
    return r(name, "User")


def _kpi(name, source, value, filters=(), tooltip=()):
    return Chart(name, source, "Text", label=value, tooltip=tuple(tooltip), filters=filters)


def _bar(name, source, category, value, filters=(), tooltip=(), subtitle=""):
    return Chart(name, source, "Bar", columns=(value,), rows=(r(category),), tooltip=tuple(tooltip),
                 filters=filters, subtitle=subtitle, sort_by_value=category != "Bed Tier",
                 category_order=(*BED_TIERS, "Unavailable") if category == "Bed Tier" else ())


def _tiles(charts, bounds):
    return tuple(Tile(chart, rect) for chart, rect in zip(charts, bounds, strict=True))


def _cards(charts, y=18600):
    width = 95000 // len(charts)
    return _tiles(charts, [(2500 + i * width, y, width - 850, 12500) for i in range(len(charts))])


def dashboard_design(context):
    latest = context["latest_year"]
    phase5 = context["phase5"]
    n = context["scenario_baseline"]["n_hospitals"]
    history = phase5["summary"]["forecast_history"]["longest_compatible_eligible_history"]
    association = phase5["associations"]
    op18 = association.loc[association["measure_id"].eq("OP_18B") & association["predictor"].eq("bed_occupancy")
                           & association["population"].eq("All reporting hospitals")].iloc[0]
    yearly = phase5["year_over_year"]
    change = yearly.loc[yearly["metric"].eq("margin_change") & yearly["fiscal_end_year"].eq(latest)].iloc[0]
    year_control = (YEAR, TYPE)
    weighted_margin = agg("Weighted Patient-Service Margin")
    weighted_occupancy = agg("Weighted Bed Occupancy")
    margin_n = agg("Margin-Eligible Hospitals")
    hospital_n = agg("Reporting Hospitals")
    financial_tooltip = (hospital_n, margin_n, r("Net Patient Revenue", "Sum"), r("Operating Expenses", "Sum"))

    executive = Dashboard(
        "Executive Overview", "Financial health and inpatient utilization for the selected fiscal end-year cohort.",
        _cards((
            _kpi("Reporting hospitals", "annual", hospital_n, FISCAL),
            _kpi("Net patient revenue · USD billions", "annual", agg("Patient Revenue USD Billions"), FISCAL),
            _kpi("Weighted patient-service margin", "annual", weighted_margin, FISCAL, financial_tooltip),
            _kpi("Weighted bed occupancy", "annual", weighted_occupancy, FISCAL, (r("Eligible Available Bed Days", "Sum"),)),
        )) + _tiles((
            _bar("Weighted margin by hospital type", "annual", "Hospital Type", weighted_margin, FISCAL, financial_tooltip),
            Chart("Annual margin by fiscal end year", "annual", "Bar", columns=(r("Fiscal End Year"),),
                  rows=(weighted_margin,), tooltip=(margin_n,), filters=(IN_TYPE,),
                  subtitle="All fiscal end years · population changes between years"),
        ), ((2500, 32900, 56500, 47800), (60000, 32900, 37500, 47800))), year_control,
        notes=(((2500, 82700, 95000, 11200),
                f"Archive finding · {int(change['n']):,} eligible contiguous hospital pairs had a median margin change of "
                f"{100 * change['median_change']:+.2f} percentage points through FY{latest}. "
                "The annual chart shows cross-sections with different reporting populations."),),
    )

    financial = Dashboard(
        "Financial Intelligence", "Patient-service finances and comparable year-over-year filings. Select a state bar to narrow hospital detail.",
        _tiles((
            _kpi("Operating expenses · USD billions", "annual", agg("Operating Expenses USD Billions"), FISCAL),
            _kpi("Reported net income · USD billions", "annual", agg("Net Income USD Billions"), FISCAL),
            _bar("Weighted margin by filing state", "annual", "Filing State", weighted_margin, FISCAL, financial_tooltip),
            _bar("Median contiguous margin change · pp", "annual", "Hospital Type", r("Margin Change pp", "Median"),
                 (*FISCAL, ("Comparable Filing", "Contiguous prior year")), (r("Margin Change pp", "Count"),)),
            Chart("Hospital financial detail", "annual", "Text", rows=(r("Filing State"), r("Hospital and CCN")),
                  label=weighted_margin, filters=FISCAL,
                  tooltip=(*financial_tooltip, r("Fiscal Start", "Attribute"), r("Fiscal End", "Attribute"),
                           r("Contiguous Revenue Change", "Median"), r("Contiguous Expense Change", "Median")),
                  subtitle="Margin by hospital · hover for revenue, expense and exact fiscal dates"),
        ), ((2500, 18600, 46750, 10800), (50100, 18600, 47400, 10800), (2500, 30900, 43700, 62200),
            (47200, 30900, 50300, 23700), (47200, 55600, 50300, 37500))), year_control,
    )

    operations = Dashboard(
        "Hospital Operations", "Compare reported capacity, volume and expense intensity across hospital peers.",
        _tiles((
            _bar("Weighted occupancy by bed tier", "annual", "Bed Tier", weighted_occupancy, FISCAL,
                 (hospital_n, r("Eligible Inpatient Days", "Sum"), r("Eligible Available Bed Days", "Sum"))),
            _bar("All-service cost per discharge by type", "annual", "Hospital Type",
                 agg("Weighted All-Service Cost per Discharge"), FISCAL,
                 (agg("Weighted All-Service Cost per Inpatient Day"), r("Eligible Cost Discharges", "Sum"))),
            Chart("Beds and inpatient discharges by hospital", "annual", "Circle", columns=(r("Period-End Beds", "Sum"),),
                  rows=(r("Inpatient Discharges", "Sum"),), detail=(r("Facility CCN"),),
                  tooltip=(r("Hospital Name", "Attribute"), r("Hospital Type", "Attribute"), r("Filing State", "Attribute"),
                           r("Hospital Bed Occupancy", "Attribute"), r("Hospital Cost per Discharge", "Attribute")),
                  filters=(*FISCAL, IN_STATE), subtitle="One mark per CCN · use the filing-state selector"),
        ), ((2500, 18600, 47000, 29700), (50500, 18600, 47000, 29700), (2500, 49900, 95000, 34100))),
        (*year_control, FILING_STATE),
        notes=(((2500, 85700, 95000, 7200), "Intensity uses all-service costs and inpatient denominators. Occupancy uses eligible paired bed days."),),
    )

    quality = Dashboard(
        "Quality & Performance", "Choose an ED measure. Its published interval determines the cohort and the score units.",
        _cards((
            _kpi("Published facilities", "quality", agg("Published Facilities"), (IN_ED,), (r("Measurement Window", "Attribute"),)),
            _kpi("Published numeric scores", "quality", agg("Published Numeric Scores"), (IN_ED,), (r("Measurement Window", "Attribute"),)),
            _kpi("Numeric scores with exact annual filing", "quality", agg("Exact Numeric Scores"), (IN_ED,), (r("Measurement Window", "Attribute"),)),
        )) + _tiles((
            _bar("Published quality score status", "quality", "Quality Status", agg("Published Facilities"), (IN_ED,),
                 (r("Measurement Window", "Attribute"),)),
            _bar("Alignment with accepted fiscal records", "quality", "Accepted Fiscal Alignment", agg("Published Facilities"),
                 (IN_ED,), (r("Measurement Window", "Attribute"),)),
            Chart("Occupancy and ED scores · exact dates", "quality", "Circle", columns=(r("Matched Hospital Occupancy", "Avg"),),
                  rows=(r("ED Score in Display Units", "Avg"),), detail=(r("Facility CCN"),),
                  tooltip=(r("Hospital Name", "Attribute"), r("Hospital Type", "Attribute"), r("Measurement Window", "Attribute"),
                           r("ED Score Unit", "Attribute"), r("Reported Sample Count", "Attribute"), r("Matched Patient-Service Margin", "Attribute")),
                  filters=(IN_ED, ("Scatter Eligibility", "Include")),
                  subtitle="OP-18b in minutes · OP-22 in percent"),
        ), ((2500, 32900, 40300, 23500), (2500, 57400, 40300, 26600), (43800, 32900, 53700, 51100))), (ED,),
        notes=(((2500, 85700, 95000, 7300),
                f"Archive finding · occupancy and OP-18b duration had Spearman ρ {op18['rho']:.3f} across {int(op18['n']):,} "
                "exact-window complete pairs. This is a facility-level association."),),
    )

    scenarios = Dashboard(
        "Financial Scenarios", f"Uniform revenue and expense changes on the observed FY{latest} margin basis of {n:,} eligible hospitals.",
        _cards((
            _kpi("Observed basis margin", "scenario_basis", r("Basis Margin", "Min"), tooltip=(r("Basis Revenue", "Min"), r("Basis Expense", "Min"))),
            _kpi("Selected hypothetical margin", "scenario_basis", agg("Selected Hypothetical Margin"), tooltip=(agg("Selected Margin Change pp"),)),
            _kpi("Revenue growth to break even", "scenario_basis", agg("Revenue Growth to Break Even")),
        )) + _tiles((
            Chart("Margin sensitivity grid", "scenario_grid", "Square", columns=(r("Revenue Shock"),), rows=(r("Expense Shock"),),
                  color=r("Scenario Margin", "Min"), label=r("Scenario Margin", "Min"),
                  tooltip=(r("Scenario Status", "Attribute"), r("Scenario Revenue", "Min"), r("Scenario Expense", "Min"),
                           r("Scenario Margin Change", "Min")), subtitle="Rows are expense shocks · columns are revenue shocks"),
        ), ((2500, 32900, 58500, 57300),)), (REVENUE_SHOCK, EXPENSE_SHOCK),
        notes=(((62000, 32900, 35500, 57300),
                f"READING THE GRID\n\nThe zero-shock cell is the observed FY{latest} cohort. The remaining cells are hypothetical. "
                "The assumption controls update the selected margin and break-even cards.\n\n"
                f"The longest eligible contiguous history is {history} years. These static calculations hold hospital mix and volume fixed."),),
    )

    methodology = Dashboard(
        "Data Quality & Methodology", "Read these counts within their labeled source or eligibility cohort.",
        _tiles((
            _bar("Published records by source", "coverage", "Coverage Category", r("Records", "Sum"),
                 (("Coverage Topic", "Published source inputs"),)),
            Chart(f"FY{latest} KPI eligibility", "coverage", "Bar", columns=(r("Records", "Sum"),),
                  rows=(r("Coverage Cohort"), r("Coverage Category")), filters=(("Coverage Topic", "FY KPI inputs"),)),
            Chart("Quality coverage within exact fiscal windows", "coverage", "Bar", columns=(r("Records", "Sum"),),
                  rows=(r("Coverage Cohort"), r("Coverage Category")), filters=(("Coverage Topic", "Exact-window score availability"),)),
        ), ((2500, 15700, 44400, 23900), (2500, 40700, 44400, 25000), (47900, 15700, 49600, 50000))),
        notes=(((2500, 67300, 95000, 23800),
                "FISCAL COHORT\nOne accepted filing of 350–380 days per CCN and end year. Weighted rates use paired components. "
                "Same-hospital change requires contiguous dates.\n\n"
                "QUALITY COHORT\nOne published measure and date window per facility. Scores join on CCN and both dates. "
                "Suppressed and unavailable values remain missing.\n\n"
                "SOURCES\nCMS Hospital Provider Cost Report and Care Compare Hospital General Information and Timely and Effective Care."),),
    )
    return executive, financial, operations, quality, scenarios, methodology
