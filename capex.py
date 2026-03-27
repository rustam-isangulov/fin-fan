"""
capex.py
--------
ISBL / OSBL / Total CAPEX, sustaining CAPEX, and depreciation calculations.

Formula (matching CAPEX_Estimation.xlsx case block):

    ISBL_unit = ref_isbl_today_usdM × (C_bpd / C_ref_bpd) ^ n × cost_index

where:
  ref_isbl_today_usdM  = Total ISBL at reference capacity (lookup table col 10),
                          which already incorporates indirect and location factors
                          at the reference year.
  (C / C_ref) ^ n      = capacity scaling factor (power-law)
  cost_index           = escalation from reference year to today (e.g. 1.10)

Total ISBL = Σ ISBL_unit

Total CAPEX = Total ISBL × (1 + osbl_factor)   [OSBL added on top of ISBL]

Sustaining CAPEX / yr = Total ISBL × sustaining_capex_pct

Depreciation / yr     = Total CAPEX / depreciation_years  (straight-line)
"""

from __future__ import annotations
from typing import Dict, List, Optional
import math


def _lookup(unit_type: str, unit_params: list) -> Optional[dict]:
    """
    Find the matching unit params entry.
    Strategy: exact match first (including alias expansion), then the
    longest-prefix match.  This avoids false hits such as 'FCC Naphtha
    Hydrotreater' matching the short 'FCC' entry before reaching the
    exact match further down the list.
    """
    aliases = {
        "alkylation": "alkylation (h2so4)",
        "reformer": "reformer (ccr)",
    }
    name_norm = unit_type.lower().strip()
    resolved  = aliases.get(name_norm, name_norm)

    best_prefix     = None
    best_prefix_len = 0

    for u in unit_params:
        ref_norm = u["unit_type"].lower().strip()

        # Exact match (after alias expansion on the input name)
        if ref_norm == resolved or ref_norm == name_norm:
            return u

        # Reverse alias: input is the lookup key, ref is alias target
        if aliases.get(ref_norm) == name_norm:
            return u

        # Prefix match — keep track of the LONGEST (most specific) hit
        if name_norm.startswith(ref_norm) or ref_norm.startswith(name_norm):
            if len(ref_norm) > best_prefix_len:
                best_prefix_len = len(ref_norm)
                best_prefix = u

    return best_prefix


def compute_unit_isbl(
    unit_name: str,
    capacity_kbpd: float,
    unit_params: list,
    cost_index: float,
    indirect_factor: float,
    location_factor: float,
) -> dict:
    """
    Compute ISBL for a single unit.

    Parameters
    ----------
    unit_name       : unit name as it appears in the USC Plan
    capacity_kbpd   : actual flow rate from USC Plan (kbbl/d)
    unit_params     : list of dicts from unit_params.yaml
    cost_index      : escalation multiplier (e.g. 1.10)
    indirect_factor : kept for API compatibility — already baked into ref_isbl_today
    location_factor : kept for API compatibility — already baked into ref_isbl_today

    Returns
    -------
    dict with calculation details and isbl_usdM
    """
    u = _lookup(unit_name, unit_params)
    if u is None:
        return {
            "unit_name": unit_name,
            "capacity_kbpd": capacity_kbpd,
            "ref_capacity": None,
            "n": None,
            "ref_isbl_today_usdM": None,
            "isbl_usdM": None,
            "matched": False,
            "warning": f"No lookup entry found for '{unit_name}'",
        }

    ref_capacity = u["ref_capacity"]           # Cref in bbl/d
    n = u["n"]                                 # scaling exponent
    ref_isbl = u.get("ref_isbl_today_usdM")    # Total ISBL at Cref (pre-escalated)

    if ref_capacity is None or ref_capacity == 0 or n is None or ref_isbl is None:
        return {
            "unit_name": unit_name,
            "capacity_kbpd": capacity_kbpd,
            "ref_capacity": ref_capacity,
            "n": n,
            "ref_isbl_today_usdM": ref_isbl,
            "isbl_usdM": None,
            "matched": True,
            "warning": "Missing ref_capacity, n, or ref_isbl_today_usdM",
        }

    # Convert kbpd → bpd for the capacity ratio
    capacity_bpd = capacity_kbpd * 1000.0
    ratio = capacity_bpd / ref_capacity
    scale_factor = ratio ** n

    # ref_isbl_today_usdM (lookup col 10) already includes cost_index,
    # indirect_factor and location_factor at the reference capacity.
    # The case formula is simply:  ISBL = ref_isbl_today × (C/C_ref)^n
    # The cost_index parameter is stored for transparency / sidebar display,
    # but is intentionally NOT re-applied here (it is already baked in).
    isbl = ref_isbl * scale_factor

    return {
        "unit_name": unit_name,
        "capacity_kbpd": capacity_kbpd,
        "ref_capacity": ref_capacity,
        "n": n,
        "ref_isbl_today_usdM": ref_isbl,
        "scale_factor": scale_factor,
        "isbl_usdM": isbl,
        "matched": True,
        "warning": None,
    }


def compute_capex_summary(
    units: Dict[str, float],          # {unit_name: capacity_kbpd}
    unit_params: list,
    cost_index: float,
    indirect_factor: float,
    location_factor: float,
    osbl_factor: float,               # fraction (0.45) added on top of ISBL
    sustaining_capex_pct: float,      # fraction of ISBL per year
    depreciation_years: int,
) -> dict:
    """
    Compute full CAPEX, sustaining CAPEX, and depreciation for a case.

    Parameters
    ----------
    units            : {unit_name: capacity_kbpd} from USC Plan
    unit_params      : list from unit_params.yaml
    ... (see config.yaml parameter descriptions)

    Returns
    -------
    dict with:
      unit_details      : list of per-unit dicts (from compute_unit_isbl)
      total_isbl_usdM   : sum of matched ISBL values
      osbl_usdM         : OSBL addition
      total_capex_usdM  : ISBL + OSBL
      sustaining_usdM   : annual sustaining CAPEX
      depreciation_usdM : annual straight-line depreciation
      unmatched_units   : list of unit names with no lookup entry
    """
    unit_details = []
    for unit_name, capacity_kbpd in units.items():
        detail = compute_unit_isbl(
            unit_name=unit_name,
            capacity_kbpd=capacity_kbpd,
            unit_params=unit_params,
            cost_index=cost_index,
            indirect_factor=indirect_factor,
            location_factor=location_factor,
        )
        unit_details.append(detail)

    total_isbl = sum(
        d["isbl_usdM"] for d in unit_details if d["isbl_usdM"] is not None
    )
    osbl = total_isbl * osbl_factor
    total_capex = total_isbl + osbl
    sustaining = total_isbl * sustaining_capex_pct
    depreciation = total_capex / depreciation_years if depreciation_years > 0 else 0.0

    unmatched = [d["unit_name"] for d in unit_details if not d["matched"]]

    return {
        "unit_details": unit_details,
        "total_isbl_usdM": total_isbl,
        "osbl_usdM": osbl,
        "total_capex_usdM": total_capex,
        "sustaining_usdM": sustaining,
        "depreciation_usdM": depreciation,
        "unmatched_units": unmatched,
    }
