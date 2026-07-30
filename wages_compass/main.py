import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal, Optional

import numpy as np
import plotly.graph_objects as go
import polars as pl
from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

# ---------------------------------------------------------------------------
# Data loading & regression models
# ---------------------------------------------------------------------------
_HERE = Path(__file__).parent
_DATA = _HERE / "data_processed" / "retail_wages_master.csv"
_EXPERIMENTS_DB = _HERE / "data_processed" / "experiments.db"

df_raw = pl.read_csv(source=str(_DATA))

# Build regression dataset: rows where we have both wage_yearly and the metric.
# Use real (inflation-adjusted) pay and revenue so coefficients are in 2025 dollars.
_reg_df = df_raw.filter(
    pl.col(name="wage_yearly_2025usd").is_not_null()
    & pl.col(name="revenue_per_employee_real_2025usd").is_not_null()
    & pl.col(name="assumed_turnover_rate").is_not_null()
)

_pay = _reg_df.select(pl.col(name="wage_yearly_2025usd")).to_numpy().flatten()
_turnover = _reg_df.select(pl.col(name="assumed_turnover_rate")).to_numpy().flatten()
_rev_per_emp = (
    _reg_df.select(pl.col(name="revenue_per_employee_real_2025usd"))
    .to_numpy()
    .flatten()
)

# Shrinkage has fewer data points — pull separately
_shrink_df = df_raw.filter(
    pl.col(name="wage_yearly_2025usd").is_not_null()
    & pl.col(name="shrinkage_pct").is_not_null()
)
_pay_s = _shrink_df.select(pl.col(name="wage_yearly_2025usd")).to_numpy().flatten()
_shrink = _shrink_df.select(pl.col(name="shrinkage_pct")).to_numpy().flatten()

# Reference headcount for Cascio turnover cost formula.
# Mean across all rows that have headcount, pay, and a turnover rate — the same
# companies used to fit the turnover regression (Costco FY2016–2025, Walmart FY2023–2026).
_ref_hc_df = df_raw.filter(
    pl.col(name="headcount").is_not_null()
    & pl.col(name="wage_yearly_2025usd").is_not_null()
    & pl.col(name="assumed_turnover_rate").is_not_null()
)
_REF_HEADCOUNT: float = float(_ref_hc_df["headcount"].mean())
# Cascio (2006) conservative replacement-cost factor: 60% of annual salary per turnover event.
_REPLACEMENT_COST_FACTOR: float = 0.60

_oi_df = df_raw.filter(
    pl.col(name="wage_yearly_2025usd").is_not_null()
    & pl.col(name="op_income_per_employee_real_2025usd").is_not_null()
)
_pay_oi = _oi_df.select(pl.col(name="wage_yearly_2025usd")).to_numpy().flatten()
_oi = (
    _oi_df.select(pl.col(name="op_income_per_employee_real_2025usd"))
    .to_numpy()
    .flatten()
)

# Fit simple linear models (degree-1 polynomial).
# Inputs/outputs are in 2025 dollars; predict_* functions expect 2025-dollar pay.
_coef_turnover = np.polyfit(x=_pay, y=_turnover, deg=1)
_coef_rev = np.polyfit(x=_pay, y=_rev_per_emp, deg=1)
_coef_shrink = np.polyfit(x=_pay_s, y=_shrink, deg=1)
_coef_oi = np.polyfit(x=_pay_oi, y=_oi, deg=1)

# ---------------------------------------------------------------------------
# BLS benchmark data  (loaded once at startup from the pipeline-built SQLite DB)
# ---------------------------------------------------------------------------
_BLS_DB = _HERE / "data_processed" / "bls_benchmark.db"

# JOLTS: annual separation rate by industry label (fraction, e.g. 0.56 = 56%)
_jolts_benchmarks: dict[str, float] = {}

# OEWS: wage percentiles by broad SOC group (XX-0000), national cross-industry
_oews_occ: dict[str, dict] = {}

if _BLS_DB.exists():
    _bls_con = sqlite3.connect(_BLS_DB)
    for _row in _bls_con.execute(
        "SELECT industry_label, benchmark_annual_separation_rate FROM jolts_separation"
    ):
        _jolts_benchmarks[_row[0]] = _row[1] / 100.0
    for _row in _bls_con.execute(
        "SELECT occ_code, occ_title, annual_median, annual_p25, annual_p75 "
        "FROM oews WHERE naics='000000' AND occ_code LIKE '__-0000'"
    ):
        _oews_occ[_row[0]] = {
            "title":  _row[1],
            "median": _row[2],
            "p25":    _row[3],
            "p75":    _row[4],
        }
    _bls_con.close()

# Form industry option → JOLTS industry label
_JOLTS_BY_INDUSTRY: dict[str, str] = {
    "Retail":                  "Retail Trade",
    "Grocery / Food Retail":   "Retail Trade",
    "Healthcare":              "Healthcare & Social Assistance",
    "Logistics / Warehousing": "All industries",
    "Hospitality / Food Service": "Accommodation & Food Services",
    "Manufacturing":           "Manufacturing",
    "Financial Services":      "Finance & Insurance",
    "Technology":              "Information",
    "Other":                   "All industries",
}

# Form industry option → broad SOC group for OEWS wage benchmarks
_OCC_BY_INDUSTRY: dict[str, str] = {
    "Retail":                  "41-0000",  # Sales and Related
    "Grocery / Food Retail":   "41-0000",  # Sales and Related
    "Healthcare":              "31-0000",  # Healthcare Support (hourly workers)
    "Logistics / Warehousing": "53-0000",  # Transportation and Material Moving
    "Hospitality / Food Service": "35-0000",  # Food Prep and Serving
    "Manufacturing":           "51-0000",  # Production
    "Financial Services":      "43-0000",  # Office and Admin Support
    "Technology":              "15-0000",  # Computer and Mathematical
    "Other":                   "00-0000",  # All Occupations
}

# Retail JOLTS rate used as the regression anchor when BLS data is unavailable
_JOLTS_RETAIL_FALLBACK = 0.560


def predict_turnover(annual_pay: float, industry: str = "Retail") -> float:
    """Predicted turnover rate for a given annual pay and industry.

    The base regression was fit on Costco + Walmart (retail) data. For other
    industries the prediction is scaled by the ratio of that industry's JOLTS
    benchmark to the retail JOLTS benchmark, preserving the pay-sensitivity slope
    while anchoring to actual BLS industry norms.

    Floor of 5% reflects unavoidable natural attrition. No ceiling — hospitality
    and food service legitimately exceed 100% annualised.
    """
    retail_predicted = max(0.05, float(np.polyval(p=_coef_turnover, x=annual_pay)))

    jolts_label = _JOLTS_BY_INDUSTRY.get(industry, "All industries")
    industry_rate = (
        _jolts_benchmarks.get(jolts_label)
        or _jolts_benchmarks.get("All industries")
        or 0.441
    )
    retail_rate = _jolts_benchmarks.get("Retail Trade") or _JOLTS_RETAIL_FALLBACK

    return max(0.05, retail_predicted * (industry_rate / retail_rate))


def predict_revenue_per_employee(annual_pay: float) -> float:
    """Predicted revenue per employee (2025$) for a given annual pay in 2025 dollars."""
    val = float(np.polyval(p=_coef_rev, x=annual_pay))
    return max(0.0, val)


def predict_shrinkage(annual_pay: float) -> float:
    """Predicted inventory shrinkage (0–1) for a given annual pay in 2025 dollars."""
    val = float(np.polyval(p=_coef_shrink, x=annual_pay))
    return max(0.0, min(0.10, val))


def predict_turnover_cost(annual_pay: float) -> float:
    """Total annual turnover cost (2025$) via the Cascio formula, linked to predict_turnover().

    Formula: reference_headcount × turnover_rate × annual_pay × 0.60
    Using predict_turnover() ensures the 5% floor propagates here consistently —
    the two metrics can never diverge.  Reference headcount is the mean across
    all Costco + Walmart observations used in the turnover regression.
    """
    turnover_rate = predict_turnover(annual_pay=annual_pay)
    return _REF_HEADCOUNT * turnover_rate * annual_pay * _REPLACEMENT_COST_FACTOR


def predict_op_income_per_employee(annual_pay: float) -> float:
    """Predicted operating income per employee (2025$) for a given annual pay in 2025 dollars."""
    val = float(np.polyval(p=_coef_oi, x=annual_pay))
    return max(0.0, val)


# ---------------------------------------------------------------------------
# Chart builders
# ---------------------------------------------------------------------------
BG_LIGHT = "rgb(245, 245, 242)"
BG_DARK = "rgb(42, 50, 64)"


def _gauge_chart(
    value: float,
    title: str,
    suffix: str,
    fmt: str,
    axis_range: list,
    steps: list,
    threshold_value: float,
    higher_is_better: bool,
    dark_mode: str,
    display_divisor: float = 1_000.0,
) -> go.Figure:
    """Return a single Plotly gauge figure."""
    bg = BG_DARK if dark_mode == "dark" else BG_LIGHT
    font_color = "rgba(255,255,255,0.88)" if dark_mode == "dark" else "rgba(0,0,0,0.85)"
    paper_bg = bg

    # Display value
    display_val = value * 100 if suffix == "%" else value / display_divisor

    fig = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=display_val,
            number=dict(
                suffix=suffix if suffix != "%" else "%",
                prefix="" if suffix == "%" else "$",
                valueformat=fmt,
                font=dict(size=28, color=font_color),
            ),
            title=dict(text=f"<b>{title}</b>", font=dict(size=14, color=font_color)),
            gauge=dict(
                axis=dict(
                    range=axis_range,
                    tickcolor=font_color,
                    tickfont=dict(color=font_color, size=10),
                ),
                bar=dict(color="#4a90e2", thickness=0.25),
                bgcolor=paper_bg,
                borderwidth=0,
                steps=steps,
                threshold=dict(
                    line=dict(color="white", width=3),
                    thickness=0.8,
                    value=threshold_value,
                ),
            ),
        )
    )
    fig.update_layout(
        paper_bgcolor=paper_bg,
        plot_bgcolor=paper_bg,
        font=dict(color=font_color),
        margin=dict(t=80, b=20, l=20, r=20),
        height=200,
    )
    return fig


def make_gauges(hourly_pay: float, dark_mode: str) -> dict:
    """Return a dict of five Plotly gauge figure JSON strings."""
    annual_pay = hourly_pay * 2080.0

    turnover = predict_turnover(annual_pay=annual_pay)
    rev_per_emp = predict_revenue_per_employee(annual_pay=annual_pay)
    shrinkage = predict_shrinkage(annual_pay=annual_pay)
    tc = predict_turnover_cost(annual_pay=annual_pay)
    oi_per_emp = predict_op_income_per_employee(annual_pay=annual_pay)

    # ── Turnover rate gauge ───────────────────────────────────────────────────
    turnover_steps = [
        dict(range=[0, 20], color="rgba(46,160,67,0.25)"),
        dict(range=[20, 40], color="rgba(255,190,60,0.25)"),
        dict(range=[40, 80], color="rgba(220,53,69,0.25)"),
    ]
    fig_turnover = _gauge_chart(
        value=turnover,
        title="Annual Turnover Rate",
        suffix="%",
        fmt=".1f",
        axis_range=[0, 80],
        steps=turnover_steps,
        threshold_value=round(turnover * 100, 1),
        higher_is_better=False,
        dark_mode=dark_mode,
    )

    # ── Shrinkage gauge ───────────────────────────────────────────────────────
    shrink_steps = [
        dict(range=[0, 1], color="rgba(46,160,67,0.25)"),
        dict(range=[1, 2], color="rgba(255,190,60,0.25)"),
        dict(range=[2, 3], color="rgba(220,53,69,0.25)"),
    ]
    fig_shrinkage = _gauge_chart(
        value=shrinkage,
        title="Inventory Shrinkage",
        suffix="%",
        fmt=".2f",
        axis_range=[0, 3],
        steps=shrink_steps,
        threshold_value=round(shrinkage * 100, 2),
        higher_is_better=False,
        dark_mode=dark_mode,
    )

    # ── Revenue per employee gauge — display in $K ────────────────────────────
    rev_steps = [
        dict(range=[0, 400], color="rgba(220,53,69,0.25)"),
        dict(range=[400, 600], color="rgba(255,190,60,0.25)"),
        dict(range=[600, 1000], color="rgba(46,160,67,0.25)"),
    ]
    fig_rev = _gauge_chart(
        value=rev_per_emp,
        title="Revenue per Employee",
        suffix="K",
        fmt=",.0f",
        axis_range=[0, 1000],
        steps=rev_steps,
        threshold_value=round(rev_per_emp / 1000, 0),
        higher_is_better=True,
        dark_mode=dark_mode,
    )

    # ── Total turnover cost gauge — display in $B ─────────────────────────────
    # Scale calibrated to Cascio formula with mean reference headcount (~796K):
    # floor (5% rate, high pay) ≈ $1.5B; peak (low pay, high rate) ≈ $7B.
    tc_steps = [
        dict(range=[0, 2], color="rgba(46,160,67,0.25)"),
        dict(range=[2, 4], color="rgba(255,190,60,0.25)"),
        dict(range=[4, 8], color="rgba(220,53,69,0.25)"),
    ]
    fig_tc = _gauge_chart(
        value=tc,
        title="Total Turnover Cost",
        suffix="B",
        fmt=".1f",
        axis_range=[0, 8],
        steps=tc_steps,
        threshold_value=round(tc / 1e9, 1),
        higher_is_better=False,
        dark_mode=dark_mode,
        display_divisor=1e9,
    )

    # ── Operating income per employee gauge — display in $K ───────────────────
    oi_steps = [
        dict(range=[0, 10], color="rgba(220,53,69,0.25)"),
        dict(range=[10, 20], color="rgba(255,190,60,0.25)"),
        dict(range=[20, 40], color="rgba(46,160,67,0.25)"),
    ]
    fig_oi = _gauge_chart(
        value=oi_per_emp,
        title="Operating Income per Employee",
        suffix="K",
        fmt=",.0f",
        axis_range=[0, 40],
        steps=oi_steps,
        threshold_value=round(oi_per_emp / 1000, 0),
        higher_is_better=True,
        dark_mode=dark_mode,
    )

    return {
        "turnover": json.loads(fig_turnover.to_json()),
        "shrinkage": json.loads(fig_shrinkage.to_json()),
        "revenue_per_employee": json.loads(fig_rev.to_json()),
        "turnover_cost": json.loads(fig_tc.to_json()),
        "op_income_per_employee": json.loads(fig_oi.to_json()),
    }


# ---------------------------------------------------------------------------
# Component-based turnover cost model
# ---------------------------------------------------------------------------
# Default assumptions — each maps to a disclosed parameter in the API response
# so Finance can audit and challenge individual line items.
_HR_RATE: float = 28.0          # Loaded HR staff hourly rate
_VACANCY_DAYS: int = 21         # Median days a role stays open before filled
_VACANCY_LOSS: float = 0.50     # Productivity fraction lost per vacancy day
_POSTING_FLAT: float = 400.0    # Job posting flat cost
_INTERVIEW_HRS: float = 4.0     # Hiring manager interview hours per opening
_MANAGER_MULT: float = 1.5      # Manager pay as multiple of avg employee rate
_TRAINING_WEEKS: float = 2.0    # Weeks of formal onboarding/training
_TRAINER_FRAC: float = 0.50     # Trainer time as fraction of trainee time
_RAMP_WEEKS: float = 6.0        # Weeks until new hire reaches full productivity
_RAMP_LOSS: float = 0.50        # Productivity fraction lost per ramp week

# Productivity recovery — value of a tenured employee vs. a new hire in their first year.
# Represents ongoing productivity differential beyond the explicit ramp cost above.
# Sourced from SHRM research on time-to-full-productivity by role complexity.
_PRODUCTIVITY_RECOVERY_BY_INDUSTRY: dict[str, float] = {
    "Retail":                     0.15,
    "Grocery / Food Retail":      0.15,
    "Healthcare":                 0.30,
    "Logistics / Warehousing":    0.20,
    "Hospitality / Food Service": 0.12,
    "Manufacturing":              0.22,
    "Financial Services":         0.30,
    "Technology":                 0.45,
    "Other":                      0.20,
}
_PRODUCTIVITY_RECOVERY_DEFAULT: float = 0.20


def compute_cost_components(
    avg_annual_comp: float,
    overtime_hours: float = 0.0,
    manager_hours: float = 0.0,
    manager_hourly_rate: float = 0.0,
    error_cost: float = 0.0,
) -> dict:
    """Return per-event cost components for a single turnover event.

    The optional advanced inputs add three cost categories not included in the
    standard Cascio model: overtime backfill, manager time, and error/rework.
    All three default to zero so the baseline model is unchanged when omitted.
    """
    weekly = avg_annual_comp / 52.0
    daily = avg_annual_comp / 260.0
    hourly = avg_annual_comp / 2080.0

    separation = _HR_RATE * 16 + hourly * _MANAGER_MULT
    vacancy = _VACANCY_DAYS * daily * _VACANCY_LOSS
    recruiting = _POSTING_FLAT + _INTERVIEW_HRS * hourly * _MANAGER_MULT
    training = _TRAINING_WEEKS * weekly * (1 + _TRAINER_FRAC * _MANAGER_MULT)
    ramp = _RAMP_WEEKS * weekly * _RAMP_LOSS

    # Advanced cost inputs (zero by default)
    eff_manager_rate = manager_hourly_rate if manager_hourly_rate > 0 else hourly * _MANAGER_MULT
    overtime_cost = overtime_hours * hourly * 1.5
    manager_time_cost = manager_hours * eff_manager_rate
    # error_cost is passed in as a flat per-event dollar amount

    total = separation + vacancy + recruiting + training + ramp + overtime_cost + manager_time_cost + error_cost

    return {
        "separation": round(separation),
        "vacancy": round(vacancy),
        "recruiting": round(recruiting),
        "training": round(training),
        "ramp": round(ramp),
        "overtime": round(overtime_cost),
        "manager_time": round(manager_time_cost),
        "error_cost": round(error_cost),
        "total_per_event": round(total),
        "replacement_pct": round(total / avg_annual_comp * 100, 1),
    }


def compute_scenarios(
    avg_annual_comp: float,
    headcount: int,
    turnover_rate: float,
    industry: str = "Retail",
    overtime_hours: float = 0.0,
    manager_hours: float = 0.0,
    manager_hourly_rate: float = 0.0,
    error_cost: float = 0.0,
) -> list:
    """Return savings scenarios for $0/$2K/$4K/$6K/$8K annual comp increases.

    net_benefit includes both turnover cost savings and productivity recovery.
    net_benefit_conservative is turnover savings only, for disclosure purposes.
    """
    baseline_predicted = predict_turnover(avg_annual_comp, industry)
    prod_pct = _PRODUCTIVITY_RECOVERY_BY_INDUSTRY.get(industry, _PRODUCTIVITY_RECOVERY_DEFAULT)
    baseline_events = headcount * turnover_rate
    scenarios = []

    for delta in [0, 2000, 4000, 6000, 8000]:
        comp = avg_annual_comp + delta
        if delta == 0:
            rate = turnover_rate
        else:
            predicted_new = predict_turnover(comp, industry)
            rate = max(0.05, turnover_rate + (predicted_new - baseline_predicted))

        comps = compute_cost_components(comp, overtime_hours, manager_hours, manager_hourly_rate, error_cost)
        events = headcount * rate
        total = round(events * comps["total_per_event"])
        wage_cost = delta * headcount
        prevented = max(0.0, baseline_events - events)
        productivity_gain = round(prevented * comp * prod_pct)

        scenarios.append({
            "delta": delta,
            "annual_comp": round(comp),
            "hourly_equiv": round(comp / 2080, 2),
            "turnover_rate_pct": round(rate * 100, 1),
            "events": round(events, 1),
            "turnover_cost": total,
            "wage_increase_cost": wage_cost,
            "productivity_gain": productivity_gain,
        })

    baseline_cost = scenarios[0]["turnover_cost"]
    for s in scenarios:
        s["savings"] = baseline_cost - s["turnover_cost"]
        s["total_return"] = s["savings"] + s["productivity_gain"]
        s["net_benefit"] = s["total_return"] - s["wage_increase_cost"]
        s["net_benefit_conservative"] = s["savings"] - s["wage_increase_cost"]
        s["roi_pct"] = (
            round(s["total_return"] / s["wage_increase_cost"] * 100)
            if s["wage_increase_cost"] > 0
            else 0
        )

    return scenarios


def compute_salary_recommendations(
    avg_annual_comp: float,
    headcount: int,
    turnover_rate: float,
    industry: str = "Retail",
    overtime_hours: float = 0.0,
    manager_hours: float = 0.0,
    manager_hourly_rate: float = 0.0,
    error_cost: float = 0.0,
) -> list:
    """Salary recommendations toward three benchmark-relative turnover targets.

    Uses the regression SLOPE (change in rate per dollar of comp) rather than the
    absolute back-solve, which is more robust when actual rates diverge from predictions.

    already_there (True): actual rate is already at or below the target. Shows the
    annual value of the current comp advantage vs. letting standards slip to that target.

    already_there (False): shows the comp increase needed and full ROI of getting there.
    """
    a, b = _coef_turnover  # turnover = a*comp + b  (a < 0)
    if a == 0:
        return []

    jolts_label = _JOLTS_BY_INDUSTRY.get(industry, "All industries")
    industry_rate = (
        _jolts_benchmarks.get(jolts_label)
        or _jolts_benchmarks.get("All industries")
        or 0.441
    )
    retail_rate = _jolts_benchmarks.get("Retail Trade") or _JOLTS_RETAIL_FALLBACK
    scale = industry_rate / retail_rate
    # Rate change per dollar of additional comp for this industry
    rate_slope = a * scale  # negative; e.g. −0.000009 means −0.9% per $100 comp

    prod_pct = _PRODUCTIVITY_RECOVERY_BY_INDUSTRY.get(industry, _PRODUCTIVITY_RECOVERY_DEFAULT)

    targets = [
        ("At industry average",     industry_rate),
        ("15% better than average", industry_rate * 0.85),
        ("30% better than average", industry_rate * 0.70),
    ]

    baseline_events = headcount * turnover_rate
    baseline_comps = compute_cost_components(avg_annual_comp, overtime_hours, manager_hours, manager_hourly_rate, error_cost)
    baseline_cost = baseline_events * baseline_comps["total_per_event"]

    results = []
    for label, target_rate in targets:
        already_there = bool(turnover_rate <= target_rate)

        if already_there:
            # Current comp is already at or better than this target.
            # Show the annual advantage: what turnover would cost if at the target rate.
            recommended_comp = avg_annual_comp
            comp_increase = 0.0
            wage_cost = 0
            target_events = headcount * target_rate   # more events than current (worse state)
            prevented = max(0.0, target_events - baseline_events)
            turnover_savings = round(prevented * baseline_comps["total_per_event"])
            productivity_gain = round(prevented * avg_annual_comp * prod_pct)
            projected_annual_cost = round(target_events * baseline_comps["total_per_event"])
        else:
            rate_gap = target_rate - turnover_rate  # negative (reducing rate)
            comp_increase = max(0.0, rate_gap / rate_slope)
            recommended_comp = avg_annual_comp + comp_increase
            target_events = headcount * target_rate
            prevented = max(0.0, baseline_events - target_events)
            turnover_savings = round(prevented * baseline_comps["total_per_event"])
            productivity_gain = round(prevented * recommended_comp * prod_pct)
            # Net wage impact on the replacement population:
            #   what you'd spend on replacement hires at the new rate and new event count
            #   minus what you'd have spent at the old rate and old event count.
            # When turnover drops enough, this goes negative — you save on hiring wages
            # even though each hire costs more. That's the economic mechanism behind
            # the "Costco model": large rate reductions flip the sign.
            wage_cost = round(recommended_comp * target_events - avg_annual_comp * baseline_events)
            # Use baseline per-event cost so projected_annual_cost is consistent with
            # turnover_savings (both isolate the volume effect — fewer events at the same rate).
            projected_annual_cost = round(target_events * baseline_comps["total_per_event"])

        total_return = turnover_savings + productivity_gain
        net_benefit = total_return - wage_cost

        results.append({
            "label": label,
            "target_turnover_pct": round(target_rate * 100, 1),
            "recommended_comp": round(recommended_comp),
            "recommended_hourly": round(recommended_comp / 2080, 2),
            "comp_increase": round(comp_increase),
            "already_there": already_there,
            "target_events": round(target_events, 1),
            "projected_annual_cost": projected_annual_cost,
            "wage_cost": wage_cost,
            "turnover_savings": turnover_savings,
            "productivity_gain": productivity_gain,
            "total_return": total_return,
            "net_benefit": net_benefit,
        })

    return results


def compute_phased_analysis(
    avg_annual_comp: float,
    headcount: int,
    turnover_rate: float,
    industry: str = "Retail",
    n_phases: int = 3,
    years_per_phase: int = 2,
    overtime_hours: float = 0.0,
    manager_hours: float = 0.0,
    manager_hourly_rate: float = 0.0,
    error_cost: float = 0.0,
    target_rate: Optional[float] = None,
    target_label: str = "",
) -> dict:
    """Two-model phased compensation strategy toward a chosen turnover target.

    By default phases toward the JOLTS industry average. Pass target_rate and
    target_label to phase toward a more (or less) ambitious goal — e.g. 30%
    better than average — so the phased plan aligns with the recommendation
    the client actually wants to pursue.

      new_hire      — wage premium charged only against replacement events
                      (setting a higher hiring rate; incumbents advance via merit)
      full_workforce — all employees raised at each phase simultaneously
                      (eliminates pay equity concerns; larger upfront cost)
    """
    jolts_label = _JOLTS_BY_INDUSTRY.get(industry, "All industries")
    industry_rate = (
        _jolts_benchmarks.get(jolts_label)
        or _jolts_benchmarks.get("All industries")
        or 0.441
    )

    # Use the caller-supplied target if provided; default to industry average.
    effective_target = target_rate if target_rate is not None else industry_rate
    effective_label  = target_label or "industry average"

    if turnover_rate <= effective_target:
        return {"already_at_benchmark": True}

    a, _b = _coef_turnover
    retail_rate = _jolts_benchmarks.get("Retail Trade") or _JOLTS_RETAIL_FALLBACK
    scale = industry_rate / retail_rate
    rate_slope = a * scale
    if rate_slope == 0:
        return {}

    total_comp_increase = max(0.0, (effective_target - turnover_rate) / rate_slope)

    baseline_comps = compute_cost_components(avg_annual_comp, overtime_hours, manager_hours, manager_hourly_rate, error_cost)
    baseline_events = headcount * turnover_rate
    prod_pct = _PRODUCTIVITY_RECOVERY_BY_INDUSTRY.get(industry, _PRODUCTIVITY_RECOVERY_DEFAULT)

    phases = []
    cum_new_hire = 0
    cum_full = 0

    for i in range(1, n_phases + 1):
        phase_comp = avg_annual_comp + total_comp_increase * i / n_phases
        # Apply marginal improvement from the slope to the ACTUAL entered rate.
        # Using predict_turnover() gives an absolute regression prediction that
        # diverges from the user's actual rate when they out/under-perform the model.
        # The slope approach keeps phases anchored to their real starting position.
        phase_rate = max(0.05, turnover_rate + rate_slope * (phase_comp - avg_annual_comp))
        phase_events = headcount * phase_rate
        prevented = max(0.0, baseline_events - phase_events)

        turnover_savings = round(prevented * baseline_comps["total_per_event"])
        productivity_gain = round(prevented * phase_comp * prod_pct)
        total_return = turnover_savings + productivity_gain

        # New-hire model: net change in replacement-hire wages vs. doing nothing
        wage_new_hire = round(phase_comp * phase_events - avg_annual_comp * baseline_events)
        net_new_hire = total_return - wage_new_hire
        cum_new_hire += net_new_hire * years_per_phase

        # Full-workforce model: all employees raised to this phase's comp
        wage_full = round((phase_comp - avg_annual_comp) * headcount)
        net_full = total_return - wage_full
        cum_full += net_full * years_per_phase

        phases.append({
            "phase": i,
            "year_label": f"Year {(i - 1) * years_per_phase + 1}–{i * years_per_phase}",
            "target_comp":    round(phase_comp),
            "target_hourly":  round(phase_comp / 2080, 2),
            "target_rate_pct": round(phase_rate * 100, 1),
            "target_events":  round(phase_events, 1),
            "prevented_events": round(prevented, 1),
            "turnover_savings": turnover_savings,
            "productivity_gain": productivity_gain,
            "total_return":   total_return,
            "new_hire": {
                "wage_cost":  wage_new_hire,
                "net_annual": net_new_hire,
                "cumulative": cum_new_hire,
            },
            "full_workforce": {
                "wage_cost":  wage_full,
                "net_annual": net_full,
                "cumulative": cum_full,
            },
        })

    def _breakeven_year(model_key: str):
        running = 0
        for p in phases:
            for yr in range(years_per_phase):
                running += p[model_key]["net_annual"]
                if running >= 0:
                    return (p["phase"] - 1) * years_per_phase + yr + 1
        return None

    return {
        "baseline_events":      round(baseline_events, 1),
        "baseline_annual_cost": round(baseline_events * baseline_comps["total_per_event"]),
        "total_comp_increase":  round(total_comp_increase),
        "target_label":         effective_label,
        "target_rate_pct":      round(effective_target * 100, 1),
        "n_phases":             n_phases,
        "years_per_phase":      years_per_phase,
        "phases":               phases,
        "five_year_new_hire":   cum_new_hire,
        "five_year_full":       cum_full,
        "breakeven_new_hire_year": _breakeven_year("new_hire"),
        "breakeven_full_year":     _breakeven_year("full_workforce"),
    }


def make_cost_breakdown_chart(
    components: dict, headcount: int, turnover_rate: float, dark_mode: str
) -> dict:
    """Horizontal bar showing annual turnover cost by component.

    The three advanced-input components (overtime, manager_time, error_cost) are only
    rendered when non-zero, keeping the baseline chart uncluttered.
    """
    bg = BG_DARK if dark_mode == "dark" else BG_LIGHT
    fc = "rgba(255,255,255,0.88)" if dark_mode == "dark" else "rgba(0,0,0,0.85)"
    events = headcount * turnover_rate

    base_keys    = ["separation", "vacancy", "recruiting", "training", "ramp"]
    base_labels  = ["Separation", "Vacancy", "Recruiting", "Training", "Productivity Ramp"]
    base_colors  = ["#c0392b", "#e67e22", "#4a90e2", "#27ae60", "#8e44ad"]

    advanced = [
        ("overtime",     "Overtime Backfill",  "#d4a017"),
        ("manager_time", "Manager Time",        "#1a7a5e"),
        ("error_cost",   "Error / Rework",      "#7d3c98"),
    ]

    keys, labels, colors = list(base_keys), list(base_labels), list(base_colors)
    for key, label, color in advanced:
        if components.get(key, 0) > 0:
            keys.append(key)
            labels.append(label)
            colors.append(color)

    values = [round(components[k] * events) for k in keys]

    def _abbrev(v: int) -> str:
        if abs(v) >= 1_000_000:
            return f"${v / 1_000_000:.1f}M"
        if abs(v) >= 1_000:
            return f"${v / 1_000:.0f}K"
        return f"${v:,}"

    n_bars = len(labels)
    height = max(220, 40 * n_bars + 60)

    fig = go.Figure(go.Bar(
        x=values, y=labels, orientation="h",
        marker_color=colors,
        text=[_abbrev(v) for v in values],
        textposition="outside",
        textfont=dict(color=fc, size=11),
    ))
    fig.update_layout(
        paper_bgcolor=bg, plot_bgcolor=bg,
        font=dict(color=fc, size=12),
        margin=dict(t=10, b=10, l=145, r=160),
        height=height,
        xaxis=dict(showgrid=False, showticklabels=False, zeroline=False),
        yaxis=dict(tickfont=dict(size=12, color=fc)),
        bargap=0.38,
    )
    return json.loads(fig.to_json())


def make_benchmark_scatter(
    avg_annual_comp: float, turnover_rate: float, dark_mode: str, industry: str = "Retail"
) -> dict:
    """Scatter showing customer position vs. BLS industry benchmarks.

    Vertical dashed lines: OEWS P25 / median / P75 wages for the occupation group
    that best represents this industry (source: BLS OEWS 2023 national).
    Horizontal dashed line: JOLTS industry average annual separation rate
    (source: BLS JOLTS 2015–2025 average).
    """
    bg = BG_DARK if dark_mode == "dark" else BG_LIGHT
    fc = "rgba(255,255,255,0.88)" if dark_mode == "dark" else "rgba(0,0,0,0.85)"
    gc = "rgba(255,255,255,0.08)" if dark_mode == "dark" else "rgba(0,0,0,0.07)"

    shapes: list[dict] = []
    annotations: list[dict] = []

    # OEWS wage reference lines (P25 / median / P75)
    occ_code = _OCC_BY_INDUSTRY.get(industry, "00-0000")
    occ = _oews_occ.get(occ_code) or _oews_occ.get("00-0000") or {}
    occ_title = occ.get("title", "All Occupations")

    wage_refs = [
        ("P25",    occ.get("p25"),    "rgba(100,200,100,0.80)"),
        ("Median", occ.get("median"), "rgba(255,200,0,0.90)"),
        ("P75",    occ.get("p75"),    "rgba(255,130,50,0.80)"),
    ]
    for label, val, color in wage_refs:
        if not val:
            continue
        x_k = val / 1000
        shapes.append(dict(
            type="line", x0=x_k, x1=x_k, y0=0, y1=1, yref="paper",
            line=dict(color=color, width=1.5, dash="dot"),
        ))
        annotations.append(dict(
            x=x_k, y=0.98, yref="paper",
            text=f"BLS {label}<br>${x_k:.0f}K",
            font=dict(color=color, size=9),
            showarrow=False, xanchor="center", yanchor="top",
        ))

    # JOLTS industry benchmark horizontal line
    jolts_label = _JOLTS_BY_INDUSTRY.get(industry, "All industries")
    industry_rate = (
        _jolts_benchmarks.get(jolts_label)
        or _jolts_benchmarks.get("All industries")
        or 0.441
    )
    benchmark_pct = industry_rate * 100
    shapes.append(dict(
        type="line", x0=0, x1=1, xref="paper", y0=benchmark_pct, y1=benchmark_pct,
        line=dict(color="rgba(74,144,226,0.75)", width=1.5, dash="dash"),
    ))
    annotations.append(dict(
        x=0.02, xref="paper", y=benchmark_pct,
        text=f"Industry avg: {benchmark_pct:.0f}%",
        font=dict(color="rgba(74,144,226,0.95)", size=9),
        showarrow=False, xanchor="left", yanchor="bottom",
    ))

    # Customer dot
    dot = go.Scatter(
        x=[avg_annual_comp / 1000], y=[turnover_rate * 100],
        mode="markers",
        marker=dict(size=14, color="#e07b39", line=dict(color="white", width=2)),
        name="Your organization",
        hovertemplate="Pay: $%{x:.0f}K · Your rate: %{y:.1f}%<extra></extra>",
    )

    y_max = max(benchmark_pct * 1.4, turnover_rate * 100 * 1.4, 60)

    fig = go.Figure([dot])
    fig.update_layout(
        paper_bgcolor=bg, plot_bgcolor=bg,
        font=dict(color=fc, size=12),
        margin=dict(t=30, b=50, l=55, r=20),
        height=260,
        shapes=shapes,
        annotations=annotations,
        xaxis=dict(
            title=dict(text=f"Avg Annual Compensation ($K) — BLS ref: {occ_title}", font=dict(color=fc, size=10)),
            gridcolor=gc, tickfont=dict(color=fc),
            range=[20, 130],
        ),
        yaxis=dict(
            title=dict(text="Annual Turnover Rate (%)", font=dict(color=fc)),
            gridcolor=gc, tickfont=dict(color=fc),
            range=[0, y_max],
        ),
        legend=dict(
            bgcolor="rgba(0,0,0,0)", font=dict(color=fc, size=11),
            x=0.98, xanchor="right", y=0.02, yanchor="bottom",
        ),
    )
    return json.loads(fig.to_json())


# ---------------------------------------------------------------------------
# Experiment tracking database
# ---------------------------------------------------------------------------
def _init_experiments_db() -> None:
    _EXPERIMENTS_DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(_EXPERIMENTS_DB)
    con.execute("""
        CREATE TABLE IF NOT EXISTS experiments (
            id TEXT PRIMARY KEY,
            created_at TEXT,
            label TEXT,
            industry TEXT,
            headcount INTEGER,
            baseline_comp REAL,
            baseline_rate REAL,
            baseline_cost REAL,
            target_comp REAL,
            target_rate REAL,
            projected_savings REAL,
            projected_net REAL,
            start_date TEXT,
            status TEXT
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS checkins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            experiment_id TEXT,
            checkin_date TEXT,
            current_comp REAL,
            current_separations INTEGER,
            current_headcount INTEGER,
            notes TEXT
        )
    """)
    con.commit()
    con.close()

_init_experiments_db()


# ---------------------------------------------------------------------------
# Analyze request/response
# ---------------------------------------------------------------------------
class AnalyzeRequest(BaseModel):
    industry: str = "Other"
    headcount: int = 100
    avg_annual_comp: float = 40000.0
    turnover_rate: Optional[float] = None   # fraction 0–1; takes precedence
    separations: Optional[int] = None       # used when turnover_rate is None
    metro: str = ""
    uses_comp_tools: bool = False
    dark_mode: str = "light"
    # Advanced cost inputs — all optional; 0 means "use default model only"
    overtime_hours_per_vacancy: float = 0.0   # OT hours worked per open position, at 1.5× employee rate
    manager_hours_per_event: float = 0.0      # manager hours consumed per turnover event
    manager_hourly_rate: float = 0.0          # loaded manager rate; 0 = default to employee rate × 1.5
    error_cost_per_new_hire: float = 0.0      # error/rework/waste cost during first 90 days per new hire


class ExperimentCreate(BaseModel):
    label: str = ""
    industry: str
    headcount: int
    baseline_comp: float
    baseline_rate: float   # fraction, e.g. 0.52 = 52%
    baseline_cost: float
    target_comp: float
    target_rate: float     # fraction
    projected_savings: float
    projected_net: float


class CheckinCreate(BaseModel):
    current_comp: float
    current_separations: int
    current_headcount: int
    notes: str = ""


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------
app = FastAPI(title="Wages Compass", version="1.0.0")

from wages_compass.survey_routes import router as _survey_router
app.include_router(_survey_router)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.plot.ly; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; "
        "connect-src 'self'; "
        "font-src 'self';"
    )
    return response


DarkMode = Annotated[Literal["light", "dark"], Query()]


@app.get(path="/", response_class=HTMLResponse)
async def root():
    return HTMLResponse(content=(_HERE / "index.html").read_text(encoding="utf-8"))


@app.get(path="/api/gauges")
async def gauges_endpoint(
    hourly_pay: float = Query(default=15.0, ge=7.25, le=100.0),
    dark_mode: DarkMode = "light",
):
    charts = make_gauges(hourly_pay=hourly_pay, dark_mode=dark_mode)
    return JSONResponse(content=charts)


@app.post(path="/api/analyze")
async def analyze_endpoint(req: AnalyzeRequest):
    # Resolve turnover rate
    if req.turnover_rate is not None:
        rate = max(0.01, min(1.0, req.turnover_rate))
    elif req.separations is not None:
        rate = max(0.01, min(1.0, req.separations / req.headcount))
    else:
        rate = predict_turnover(req.avg_annual_comp, req.industry)

    comp = req.avg_annual_comp
    hc = req.headcount
    dm = req.dark_mode
    ind = req.industry
    ot_hrs  = req.overtime_hours_per_vacancy
    mgr_hrs = req.manager_hours_per_event
    mgr_rate = req.manager_hourly_rate
    err_cost = req.error_cost_per_new_hire

    components = compute_cost_components(comp, ot_hrs, mgr_hrs, mgr_rate, err_cost)
    events = hc * rate
    total_annual = round(events * components["total_per_event"])

    prod_pct = _PRODUCTIVITY_RECOVERY_BY_INDUSTRY.get(ind, _PRODUCTIVITY_RECOVERY_DEFAULT)
    scenarios = compute_scenarios(comp, hc, rate, ind, ot_hrs, mgr_hrs, mgr_rate, err_cost)
    recommendations = compute_salary_recommendations(comp, hc, rate, ind, ot_hrs, mgr_hrs, mgr_rate, err_cost)

    # Phase toward the most profitable actionable target (highest net_benefit
    # among recommendations that still require a comp increase).
    actionable = [r for r in recommendations if not r["already_there"]]
    if actionable:
        best = max(actionable, key=lambda r: r["net_benefit"])
        phased = compute_phased_analysis(
            comp, hc, rate, ind,
            overtime_hours=ot_hrs, manager_hours=mgr_hrs,
            manager_hourly_rate=mgr_rate, error_cost=err_cost,
            target_rate=best["target_turnover_pct"] / 100.0,
            target_label=best["label"],
        )
    else:
        phased = compute_phased_analysis(
            comp, hc, rate, ind,
            overtime_hours=ot_hrs, manager_hours=mgr_hrs,
            manager_hourly_rate=mgr_rate, error_cost=err_cost,
        )
    breakdown_chart = make_cost_breakdown_chart(components, hc, rate, dm)
    scatter_chart = make_benchmark_scatter(comp, rate, dm, ind)

    return JSONResponse(content={
        "industry": ind,
        "metro": req.metro,
        "headcount": hc,
        "avg_annual_comp": comp,
        "turnover_rate_pct": round(rate * 100, 1),
        "annual_events": round(events, 1),
        "components": components,
        "total_annual_cost": total_annual,
        "benchmark_turnover_pct": round(predict_turnover(comp, ind) * 100, 1),
        "scenarios": scenarios,
        "recommendations": recommendations,
        "phased_analysis": phased,
        "charts": {
            "breakdown": breakdown_chart,
            "scatter": scatter_chart,
        },
        "assumptions": {
            "hr_hourly_rate": _HR_RATE,
            "vacancy_days": _VACANCY_DAYS,
            "vacancy_loss_pct": int(_VACANCY_LOSS * 100),
            "training_weeks": _TRAINING_WEEKS,
            "ramp_weeks": _RAMP_WEEKS,
            "ramp_loss_pct": int(_RAMP_LOSS * 100),
            "productivity_recovery_pct": int(prod_pct * 100),
        },
    })


@app.post(path="/api/experiments")
async def create_experiment(req: ExperimentCreate):
    exp_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    today = now[:10]
    con = sqlite3.connect(_EXPERIMENTS_DB)
    con.execute(
        "INSERT INTO experiments VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (exp_id, now, req.label, req.industry, req.headcount,
         req.baseline_comp, req.baseline_rate, req.baseline_cost,
         req.target_comp, req.target_rate, req.projected_savings, req.projected_net,
         today, "active"),
    )
    con.commit()
    con.close()
    return JSONResponse(content={"id": exp_id})


@app.get(path="/api/experiments/{exp_id}")
async def get_experiment(exp_id: str):
    con = sqlite3.connect(_EXPERIMENTS_DB)
    con.row_factory = sqlite3.Row
    row = con.execute("SELECT * FROM experiments WHERE id=?", (exp_id,)).fetchone()
    if not row:
        con.close()
        return JSONResponse(content={"error": "not found"}, status_code=404)
    exp = dict(row)
    checkins = [
        dict(r) for r in con.execute(
            "SELECT * FROM checkins WHERE experiment_id=? ORDER BY checkin_date, id",
            (exp_id,),
        ).fetchall()
    ]
    con.close()
    return JSONResponse(content={"experiment": exp, "checkins": checkins})


@app.post(path="/api/experiments/{exp_id}/checkins")
async def add_checkin(exp_id: str, req: CheckinCreate):
    con = sqlite3.connect(_EXPERIMENTS_DB)
    row = con.execute("SELECT id FROM experiments WHERE id=?", (exp_id,)).fetchone()
    if not row:
        con.close()
        return JSONResponse(content={"error": "not found"}, status_code=404)
    today = datetime.now(timezone.utc).date().isoformat()
    con.execute(
        "INSERT INTO checkins (experiment_id, checkin_date, current_comp, current_separations, current_headcount, notes)"
        " VALUES (?,?,?,?,?,?)",
        (exp_id, today, req.current_comp, req.current_separations, req.current_headcount, req.notes),
    )
    con.commit()
    con.close()
    return JSONResponse(content={"ok": True})
