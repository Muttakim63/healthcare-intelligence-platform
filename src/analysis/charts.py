"""Render publication figures from the same result tables used by the notebooks."""

import matplotlib
import numpy as np

matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.ticker import PercentFormatter

from .finance import MARGIN, MIN_PEERS, OCCUPANCY

INK = "#152b3a"
MUTED = "#415a69"
TEAL = "#007d80"
BLUE = "#2c5091"
ORANGE = "#b14929"
GRID = "#dce6eb"
SOURCE = "CMS Hospital Provider Cost Report and Care Compare · pinned archive"


def _panel(title, subtitle, *, height=4.6, left=0.29):
    fig, ax = plt.subplots(figsize=(10.5, height), facecolor="white")
    fig.subplots_adjust(left=left, right=0.95, top=0.73, bottom=0.22)
    fig.text(0.04, 0.93, title, fontsize=19, weight="bold", color=INK, va="top")
    fig.text(0.04, 0.82, subtitle, fontsize=10.2, color=MUTED, va="top")
    fig.text(0.04, 0.035, SOURCE, fontsize=8.5, color=MUTED)
    ax.tick_params(axis="both", which="both", length=0, labelcolor=INK, pad=8)
    ax.spines[:].set_visible(False)
    ax.set_axisbelow(True)
    return fig, ax


def _axis(ax, label, *, percent=False, zero=True):
    ax.grid(axis="x", color=GRID)
    ax.set_xlabel(label, color=MUTED, labelpad=8)
    if zero:
        ax.axvline(0, color=MUTED, linewidth=0.9, alpha=0.8, zorder=1)
    if percent:
        ax.xaxis.set_major_formatter(PercentFormatter(xmax=1, decimals=0))


def _forest(ax, locations, estimates, lows, highs, *, color=TEAL, marker="o"):
    ax.hlines(locations, lows, highs, linewidth=2.5, color=color, zorder=2)
    ax.scatter(estimates, locations, color=color, marker=marker, s=52, zorder=3)


def _type_margin(segments, year):
    data = segments.loc[segments["segmentation"].eq("hospital_type") & segments["metric"].eq(MARGIN)
                        & segments["eligible_for_benchmark"]].sort_values("median")
    if data.empty:
        return None
    fig, ax = _panel(
        "Patient-service margin varies by hospital type",
        f"FY{year} end-year cohort · dot shows facility median, line the middle 50%, diamond the revenue-weighted margin",
        height=5, left=0.30,
    )
    y = np.arange(len(data))
    _forest(ax, y, data["median"], data["q1"], data["q3"])
    ax.scatter(data["weighted_rate"], y, marker="D", color=ORANGE, s=36, zorder=4)
    labels = {"Acute Care Hospitals": "Acute care", "Critical Access Hospitals": "Critical access",
              "Childrens": "Children’s", "Unknown": "Roster type unavailable"}
    ax.set_yticks(y, [f"{labels.get(row.group, row.group)}  ({row.n:,})" for row in data.itertuples()])
    ax.set_ylim(-0.6, len(data) - 0.4)
    _axis(ax, "Patient-service operating margin · hospitals with eligible inputs", percent=True)
    return fig


def _state_margin(segments, year):
    data = segments.loc[segments["segmentation"].eq("state_code") & segments["metric"].eq(MARGIN)
                        & segments["eligible_for_benchmark"] & segments["group"].ne("Unknown")]
    ranked = data.sort_values(["median", "group"]).reset_index(drop=True)
    if ranked.empty:
        return None
    if len(ranked) > 10:
        ranked = ranked.iloc[[*range(5), *range(len(ranked) - 5, len(ranked))]]
    fig, ax = _panel(
        "Geographic spread in reported patient-service margin",
        f"FY{year} end-year cohort · medians at both ends of the ranking · minimum {MIN_PEERS} eligible hospitals per jurisdiction",
        height=5.7, left=0.16,
    )
    y = np.arange(len(ranked))
    ax.barh(y, ranked["median"], color=np.where(ranked["median"] < 0, ORANGE, TEAL), height=0.65)
    ax.set_yticks(y, [f"{row.group}  ({row.n})" for row in ranked.itertuples()])
    _axis(ax, "Median eligible hospital margin", percent=True)
    ax.margins(x=0.10, y=0.04)
    return fig


def _quality_associations(results):
    data = results.loc[results["family"].eq("Quality") & results["population"].eq("All reporting hospitals")
                       & results["ci_low"].notna()].iloc[::-1]
    if data.empty:
        return None
    fig, ax = _panel(
        "Margin, occupancy and emergency department measures",
        "Exact facility and date matches · Spearman ρ with 95% facility-bootstrap intervals",
        height=max(5.5, 1.05 * len(data) + 1), left=0.42,
    )
    y = np.arange(len(data))
    _forest(ax, y, data["rho"], data["ci_low"], data["ci_high"])
    labels = []
    for row in data.itertuples():
        predictor = "Occupancy" if row.predictor == OCCUPANCY else "Margin"
        measure = "ED visit duration (OP-18b)" if row.measure_id == "OP_18B" else "left without being seen (OP-22)"
        interval = f"{row.window_start:%b %Y}–{row.window_end:%b %Y}"
        labels.append(f"{predictor} with {measure}\n{interval}  ·  n={row.n:,}")
    ax.set_yticks(y, labels)
    ax.set_xlim(min(-0.19, data["ci_low"].min() - 0.08), max(0.25, data["ci_high"].max() + 0.08))
    ax.set_ylim(-0.6, len(data) - 0.4)
    _axis(ax, "Spearman rank correlation (ρ)")
    return fig


def _paired_change(year_over_year, year):
    data = year_over_year.loc[year_over_year["fiscal_end_year"].eq(year) & year_over_year["ci_low"].notna()].iloc[::-1]
    if data.empty:
        return None
    fig, ax = _panel(
        "How the same hospitals changed year over year",
        f"FY{year - 1} to FY{year} · {int(data['n_contiguous'].iloc[0]):,} contiguous filings · median change and 95% bootstrap interval",
        height=5, left=0.31,
    )
    y = np.arange(len(data))
    _forest(ax, y, data["median_change"] * 100, data["ci_low"] * 100, data["ci_high"] * 100)
    names = {"revenue_change": "Net patient revenue (%)", "expense_change": "Operating expenses (%)",
             "margin_change": "Patient-service margin (pp)", "occupancy_change": "Bed occupancy (pp)"}
    ax.set_yticks(y, [f"{names[row.metric]}  ({row.n:,})" for row in data.itertuples()])
    ax.set_ylim(-0.6, len(data) - 0.4)
    ax.set_xlim(min(-0.4, data["ci_low"].min() * 100 - 0.4), max(0.6, data["ci_high"].max() * 100 + 0.7))
    _axis(ax, "Median change · % is relative change and pp is percentage-point change")
    return fig


def _cost_model(terms, summary):
    data = terms.loc[terms["term"].isin(["log_inpatient_days", "log_beds"])]
    if data.empty:
        return None
    start, end = summary["anchor_start"], summary["anchor_end"]
    sizes = summary["cost_model"]["specifications"]
    primary = sizes.get("primary", {}).get("n", 0)
    trim = sizes.get("trim_expense_p01_p99", {}).get("n", 0)
    fig, ax = _panel(
        "Reported inpatient volume and operating expense",
        f"{start:%b %Y}–{end:%b %Y} · primary n={primary:,} · expense-tail sensitivity n={trim:,} · HC3 intervals",
        height=4.8, left=0.18,
    )
    for label, offset, color, marker, legend in (
        ("primary", 0.14, TEAL, "o", "Primary"),
        ("trim_expense_p01_p99", -0.14, BLUE, "D", "Expense 1st–99th percentile"),
    ):
        subset = data.loc[data["specification"].eq(label)]
        if subset.empty:
            continue
        y = subset["term"].map({"log_inpatient_days": 1, "log_beds": 0}) + offset
        _forest(ax, y, subset["coefficient"], subset["ci_low_hc3"], subset["ci_high_hc3"], color=color, marker=marker)
        ax.scatter([], [], color=color, marker=marker, label=legend)
    ax.set_yticks([0, 1], ["Period-end beds", "Inpatient days"])
    ax.set_ylim(-0.6, 1.55)
    ax.legend(loc="upper right", frameon=False, fontsize=9, labelcolor=MUTED)
    _axis(ax, "Log–log expense coefficient · adjusted for reported type, ownership and geography", zero=False)
    return fig


def _scenarios(scenarios, year, n_hospitals):
    grid = scenarios.pivot(index="expense_assumption", columns="revenue_assumption", values="scenario_margin")
    fig, ax = _panel(
        "How margin changes under revenue and expense shocks",
        f"FY{year} basis · {n_hospitals:,} eligible hospitals · outlined cell is observed, all other cells are hypothetical",
        height=5.7, left=0.18,
    )
    fig.subplots_adjust(top=0.72, right=0.83, bottom=0.20)
    values = grid.to_numpy()
    limit = max(0.001, np.abs(values).max())
    image = ax.imshow(values, vmin=-limit, vmax=limit, cmap="RdBu", aspect="auto")
    for row, col in np.ndindex(values.shape):
        value = values[row, col]
        rgb = image.cmap(image.norm(value))[:3]
        luminance = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
        ax.text(col, row, f"{value:+.2%}", ha="center", va="center",
                color=INK if luminance > 0.55 else "white", weight="bold", fontsize=13)
        if grid.index[row] == grid.columns[col] == 0:
            ax.add_patch(Rectangle((col - 0.48, row - 0.48), 0.96, 0.96, fill=False, edgecolor=INK, linewidth=2.4))
    ax.set_xticks(range(len(grid.columns)), [f"{number:+.0%}" if number else "0%" for number in grid.columns])
    ax.set_yticks(range(len(grid.index)), [f"{number:+.0%}" if number else "0%" for number in grid.index])
    ax.set_xlabel("Net patient revenue assumption", color=MUTED, labelpad=8)
    ax.set_ylabel("Operating expense assumption", color=MUTED, labelpad=8)
    bar = fig.colorbar(image, ax=ax, fraction=0.055, pad=0.06, format=PercentFormatter(xmax=1, decimals=1))
    bar.outline.set_visible(False)
    bar.set_label("Patient-service margin", color=MUTED)
    bar.ax.tick_params(length=0, labelcolor=INK)
    return fig


def render_figures(tables, summary, directory):
    year = summary["latest_fiscal_end_year"]
    specifications = (
        ("margin_by_type", _type_margin, (tables["segment_comparisons"], year)),
        ("margin_by_state", _state_margin, (tables["segment_comparisons"], year)),
        ("quality_associations", _quality_associations, (tables["associations"],)),
        ("paired_changes", _paired_change, (tables["year_over_year"], year)),
        ("cost_drivers", _cost_model, (tables["cost_model"], summary)),
        ("scenario_sensitivity", _scenarios, (tables["scenario_grid"], year, summary["scenario_basis"]["n_hospitals"])),
    )
    directory.mkdir()
    written = []
    with plt.rc_context({"font.family": "DejaVu Sans", "font.size": 10, "axes.labelsize": 10}):
        for name, render, parameters in specifications:
            figure = render(*parameters)
            if figure is None:
                continue
            output = directory / f"{name}.png"
            try:
                figure.savefig(output, dpi=155, facecolor="white")
            finally:
                plt.close(figure)
            written.append(output)
    return written
