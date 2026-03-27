"""
opex.py
-------
Parametric OPEX estimation using per-barrel shortcut.

Formula:
    Annual throughput (bbl/yr) = nameplate_capacity_bpd × onstream_factor × 365
    OPEX ($/yr) = throughput × (opex_labor_per_bbl + opex_maint_per_bbl)

All parameters are named and configurable via config.yaml / Streamlit sidebar.
"""


def compute_opex(
    nameplate_capacity_bpd: float,
    onstream_factor: float,
    opex_labor_per_bbl: float,
    opex_maint_per_bbl: float,
) -> dict:
    """
    Compute annual OPEX.

    Parameters
    ----------
    nameplate_capacity_bpd : design throughput (bbl/day)
    onstream_factor        : availability / utilisation factor (0–1)
    opex_labor_per_bbl     : labour cost shortcut ($/bbl)
    opex_maint_per_bbl     : maintenance cost shortcut ($/bbl)

    Returns
    -------
    dict with:
      annual_throughput_mmbbl  : millions of barrels processed per year
      opex_labor_usdM          : annual labour cost ($M)
      opex_maint_usdM          : annual maintenance cost ($M)
      total_opex_usdM          : total annual OPEX ($M)
      opex_per_bbl             : combined $/bbl rate
    """
    operating_days = 365.0 * onstream_factor
    annual_throughput_bbl = nameplate_capacity_bpd * operating_days
    annual_throughput_mmbbl = annual_throughput_bbl / 1_000_000.0

    opex_labor = annual_throughput_bbl * opex_labor_per_bbl / 1_000_000.0   # $M
    opex_maint = annual_throughput_bbl * opex_maint_per_bbl / 1_000_000.0   # $M
    total_opex = opex_labor + opex_maint

    return {
        "annual_throughput_mmbbl": annual_throughput_mmbbl,
        "opex_labor_usdM": opex_labor,
        "opex_maint_usdM": opex_maint,
        "total_opex_usdM": total_opex,
        "opex_per_bbl": opex_labor_per_bbl + opex_maint_per_bbl,
    }
