"""
dcf.py
------
Discounted Cash Flow calculations: annuity factor, NPV, IRR, and annual
cash-flow profile.

Cash-flow model:
    Annual Revenue  = cash_inflow_per_day × onstream_factor × 365  ($M/yr)
    EBIT            = Revenue − OPEX − Depreciation
    Tax             = max(EBIT, 0) × tax_rate
    Net CF (yr t)   = Revenue − OPEX − Sustaining CAPEX − Tax

    NPV             = Net CF × annuity(wacc, project_life) − Total CAPEX
    IRR             = rate r such that NPV(r) = 0
"""

from __future__ import annotations
import math
from scipy.optimize import brentq


# ---------------------------------------------------------------------------
# Annuity factor
# ---------------------------------------------------------------------------

def annuity_factor(r: float, n: int) -> float:
    """
    Present-value annuity factor for uniform cash flows.

        AF = [1 - (1+r)^(-n)] / r      (r > 0)
           = n                          (r = 0)
    """
    if r == 0:
        return float(n)
    return (1 - (1 + r) ** (-n)) / r


# ---------------------------------------------------------------------------
# Annual cash-flow components
# ---------------------------------------------------------------------------

def compute_annual_cashflow(
    cash_inflow_per_day: float,   # $M/day (Objective Function from USC Plan)
    onstream_factor: float,
    total_opex_usdM: float,
    sustaining_usdM: float,
    depreciation_usdM: float,
    tax_rate: float,
) -> dict:
    """
    Compute a single representative annual net cash flow.

    Parameters
    ----------
    cash_inflow_per_day  : operative cash inflow per stream-day ($M)
    onstream_factor      : availability (0–1)
    total_opex_usdM      : annual OPEX ($M)
    sustaining_usdM      : annual sustaining CAPEX ($M)
    depreciation_usdM    : annual straight-line depreciation ($M)
    tax_rate             : corporate income tax rate (0–1)

    Returns
    -------
    dict with all line-item values in $M/yr
    """
    operating_days = 365.0 * onstream_factor
    annual_revenue = cash_inflow_per_day * operating_days        # $M/yr

    ebit = annual_revenue - total_opex_usdM - depreciation_usdM
    taxes = max(ebit, 0.0) * tax_rate

    # Net operating cash flow (for DCF)
    net_cf = annual_revenue - total_opex_usdM - sustaining_usdM - taxes

    return {
        "annual_revenue_usdM": annual_revenue,
        "total_opex_usdM": total_opex_usdM,
        "depreciation_usdM": depreciation_usdM,
        "ebit_usdM": ebit,
        "taxes_usdM": taxes,
        "sustaining_usdM": sustaining_usdM,
        "net_cf_usdM": net_cf,
    }


# ---------------------------------------------------------------------------
# NPV
# ---------------------------------------------------------------------------

def compute_npv(
    net_cf_usdM: float,
    total_capex_usdM: float,
    wacc: float,
    project_life: int,
) -> float:
    """
    NPV using a uniform-annuity approximation (consistent with Excel model).

        NPV = Net CF × AF(wacc, project_life) − Total CAPEX
    """
    af = annuity_factor(wacc, project_life)
    return net_cf_usdM * af - total_capex_usdM


# ---------------------------------------------------------------------------
# IRR  (numerical root-find)
# ---------------------------------------------------------------------------

def compute_irr(
    net_cf_usdM: float,
    total_capex_usdM: float,
    project_life: int,
    bracket: tuple = (0.0001, 5.0),
) -> float:
    """
    Solve for the discount rate r where NPV = 0.
    Returns IRR as a decimal (e.g. 0.135 = 13.5 %).
    Returns None if no root found in bracket.
    """
    def _npv(r):
        return compute_npv(net_cf_usdM, total_capex_usdM, r, project_life)

    try:
        # Check that the bracket straddles zero
        f_low = _npv(bracket[0])
        f_high = _npv(bracket[1])
        if f_low * f_high > 0:
            return None
        return brentq(_npv, bracket[0], bracket[1], xtol=1e-8, maxiter=1000)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Annual cash-flow profile (for charts)
# ---------------------------------------------------------------------------

def annual_cashflow_profile(
    net_cf_usdM: float,
    total_capex_usdM: float,
    wacc: float,
    project_life: int,
) -> list[dict]:
    """
    Return year-by-year profile including cumulative cash flow and cumulative PV.

    Year 0: construction (−Total CAPEX)
    Years 1…project_life: uniform net CF

    Returns list of dicts: {year, nominal_cf, pv_cf, cumulative_nominal, cumulative_pv}
    """
    profile = []
    cum_nominal = 0.0
    cum_pv = 0.0

    # Year 0: CAPEX outflow
    cf0 = -total_capex_usdM
    pv0 = cf0  # already at t=0
    cum_nominal += cf0
    cum_pv += pv0
    profile.append({
        "year": 0,
        "nominal_cf_usdM": cf0,
        "pv_cf_usdM": pv0,
        "cumulative_nominal_usdM": cum_nominal,
        "cumulative_pv_usdM": cum_pv,
    })

    for t in range(1, project_life + 1):
        pv_cf = net_cf_usdM / ((1 + wacc) ** t)
        cum_nominal += net_cf_usdM
        cum_pv += pv_cf
        profile.append({
            "year": t,
            "nominal_cf_usdM": net_cf_usdM,
            "pv_cf_usdM": pv_cf,
            "cumulative_nominal_usdM": cum_nominal,
            "cumulative_pv_usdM": cum_pv,
        })

    return profile


# ---------------------------------------------------------------------------
# NPV sensitivity over a range of discount rates
# ---------------------------------------------------------------------------

def npv_vs_wacc(
    net_cf_usdM: float,
    total_capex_usdM: float,
    project_life: int,
    rates: list[float] | None = None,
) -> list[dict]:
    """
    Return [{wacc_pct, npv_usdM}] over a range of discount rates.
    `rates` is a list of decimal values (e.g. [0.05, 0.06, …]).
    Defaults to 2 % → 30 % in 1 % steps.
    """
    if rates is None:
        rates = [r / 100.0 for r in range(1, 36)]
    return [
        {"wacc_pct": r * 100, "npv_usdM": compute_npv(net_cf_usdM, total_capex_usdM, r, project_life)}
        for r in rates
    ]
