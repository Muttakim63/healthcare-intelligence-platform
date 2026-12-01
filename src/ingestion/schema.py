"""CMS source columns and the typed fields used by ingestion."""

import re
from datetime import date
from decimal import Decimal
from functools import lru_cache

from .artifacts import IngestionError

COST_FIELDS = {
    "Provider CCN": "facility_id",
    "rpt_rec_num": "report_record_number",
    "Hospital Name": "facility_name",
    "State Code": "state",
    "Fiscal Year Begin Date": "fiscal_start",
    "Fiscal Year End Date": "fiscal_end",
    "Net Patient Revenue": "net_patient_revenue",
    "Less Total Operating Expense": "operating_expenses",
    "Net Income": "net_income",
    "Number of Beds": "beds",
    "Total Days (V + XVIII + XIX + Unknown)": "inpatient_days",
    "Total Bed Days Available": "available_bed_days",
    "Total Discharges (V + XVIII + XIX + Unknown)": "all_class_discharges",
}
REFERENCE_FIELDS = {
    "Facility ID": "facility_id",
    "Facility Name": "facility_name",
    "City/Town": "city",
    "State": "state",
    "Hospital Type": "hospital_type",
    "Hospital Ownership": "ownership",
    "Emergency Services": "emergency_services",
    "Hospital overall rating": "overall_rating",
}
QUALITY_FIELDS = {
    "Facility ID": "facility_id",
    "Measure ID": "measure_id",
    "Measure Name": "measure_name",
    "Score": "score",
    "Sample": "sample",
    "Footnote": "footnote",
    "Start Date": "window_start",
    "End Date": "window_end",
}
FIELDS = {
    "cost_report": COST_FIELDS,
    "hospital_reference": REFERENCE_FIELDS,
    "hospital_quality": QUALITY_FIELDS,
}
QUALITY_UNITS = {"OP_18B": "minutes", "OP_22": "fraction"}
NONNEGATIVE_COST = {"beds", "inpatient_days", "available_bed_days", "all_class_discharges"}
MISSING = {"", "na", "n/a", "null", "not available", "not applicable"}
CCN_PATTERN = re.compile(r"[A-Za-z0-9]{6}", re.ASCII)
NUMBER_PATTERN = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")

# Numeric columns in the CMS cost report API schema. Keep this list explicit so
# a new text column does not silently become a numeric column after a refresh.
COST_NUMERIC = set("""FTE - Employees on Payroll
Number of Interns and Residents (FTE)
Total Days Title V
Total Days Title XVIII
Total Days Title XIX
Total Days (V + XVIII + XIX + Unknown)
Number of Beds
Total Bed Days Available
Total Discharges Title V
Total Discharges Title XVIII
Total Discharges Title XIX
Total Discharges (V + XVIII + XIX + Unknown)
Number of Beds + Total for all Subproviders
Hospital Total Days Title V For Adults & Peds
Hospital Total Days Title XVIII For Adults & Peds
Hospital Total Days Title XIX For Adults & Peds
Hospital Total Days (V + XVIII + XIX + Unknown) For Adults & Peds
Hospital Number of Beds For Adults & Peds
Hospital Total Bed Days Available For Adults & Peds
Hospital Total Discharges Title V For Adults & Peds
Hospital Total Discharges Title XVIII For Adults & Peds
Hospital Total Discharges Title XIX For Adults & Peds
Hospital Total Discharges (V + XVIII + XIX + Unknown) For Adults & Peds
Cost of Charity Care
Total Bad Debt Expense
Cost of Uncompensated Care
Total Unreimbursed and Uncompensated Care
Total Salaries From Worksheet A
Overhead Non-Salary Costs
Depreciation Cost
Total Costs
Inpatient Total Charges
Outpatient Total Charges
Combined Outpatient + Inpatient Total Charges
Wage-Related Costs (Core)
Wage-Related Costs (RHC/FQHC)
Total Salaries (adjusted)
Contract Labor: Direct Patient Care
Wage Related Costs for Part - A Teaching Physicians
Wage Related Costs for Interns and Residents
Cash on Hand and in Banks
Temporary Investments
Notes Receivable
Accounts Receivable
Less: Allowances for Uncollectible Notes and Accounts Receivable
Inventory
Prepaid Expenses
Other Current Assets
Total Current Assets
Land
Land Improvements
Buildings
Leasehold Improvements
Fixed Equipment
Major Movable Equipment
Minor Equipment Depreciable
Health Information Technology Designated Assets
Total Fixed Assets
Investments
Other Assets
Total Other Assets
Total Assets
Accounts Payable
Salaries, Wages, and Fees Payable
Payroll Taxes Payable
Notes and Loans Payable (Short Term)
Deferred Income
Other Current Liabilities
Total Current Liabilities
Mortgage Payable
Notes Payable
Unsecured Loans
Other Long Term Liabilities
Total Long Term Liabilities
Total Liabilities
General Fund Balance
Total Fund Balances
Total Liabilities and Fund Balances
DRG Amounts Other Than Outlier Payments
DRG Amounts Before October 1
DRG Amounts After October 1
Outlier Payments For Discharges
Disproportionate Share Adjustment
Allowable DSH Percentage
Managed Care Simulated Payments
Total IME Payment
Inpatient Revenue
Outpatient Revenue
Total Patient Revenue
Less Contractual Allowance and Discounts on Patients' Accounts
Net Patient Revenue
Less Total Operating Expense
Net Income from Service to Patients
Total Other Income
Total Income
Total Other Expenses
Net Income
Cost To Charge Ratio
Net Revenue from Medicaid
Medicaid Charges
Net Revenue from Stand-Alone CHIP
Stand-Alone CHIP Charges""".casefold().splitlines())


def schema_for(source: str, headers: list[str], extra_fields: dict[str, str] | None = None) -> dict[str, str]:
    observed = {name.strip().casefold(): name for name in headers}
    expected = FIELDS[source] | (extra_fields or {})
    missing = [header for header in expected if header.casefold() not in observed]
    if missing:
        raise IngestionError(f"Missing required CSV headers: {', '.join(missing)}")
    return {observed[header.casefold()]: name for header, name in expected.items()}


def field_type(source: str, header: str, cleaned_name: str = "") -> str:
    if cleaned_name in {"fiscal_start", "fiscal_end", "window_start", "window_end"}:
        return "date"
    if cleaned_name in {"sample", "overall_rating"}:
        return "nullable integer"
    if cleaned_name == "score":
        return "measure-dependent text or numeric"
    if source == "cost_report" and header.strip().casefold() in COST_NUMERIC:
        return "nullable decimal"
    return "text"


def as_number(value: str) -> Decimal | None:
    return Decimal(value) if NUMBER_PATTERN.fullmatch(value) else None


@lru_cache(maxsize=8_192)
def as_date(value: str) -> date | None:
    try:
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            return date.fromisoformat(value)
        if re.fullmatch(r"[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}", value):
            month, day, year = map(int, value.split("/"))
            return date(year, month, day)
    except ValueError:
        return None
    return None


def normalize_ccn(value: str) -> str:
    value = value.strip()
    return value.upper() if CCN_PATTERN.fullmatch(value) else ""


def normalize_measure_id(value: str) -> str:
    return value.strip().upper().replace("-", "_")
