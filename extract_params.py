"""
extract_params.py
-----------------
One-off script that reads CAPEX_Estimation.xlsx and writes:
  - unit_params.yaml  : per-unit reference cost/capacity/exponent/F_install
  - config.yaml       : all scalar named parameters (factors, rates, etc.)

Run once (or whenever CAPEX_Estimation.xlsx changes):
    python extract_params.py

The generated YAML files are the single source of truth consumed by the app.
You may also edit them by hand to override any value.

Sheet layout (CAPEX LOOKUP):
  Row 1          : header — 'Unit', 'Capacity Unit', 'Cref', 'C', 'n', ...
  Rows 2-20      : reference unit catalogue (one unit per row)
  Row 24         : 'Case:', 'Greenfield Refinery: Master Case'   ← first case block
  Row 25         : column headers for the case unit table
  Rows 26-43     : unit rows [None, unit_name, ref_cap, flow_kbpd, n, cost_idx, indirect_idx,
                              ref_cost, location_idx, ratio, scale_factor, direct_today, d+i, isbl]
  Row 44         : [None, …, 'TOTAL CAPEX:', <value>]
  Row 48         : 'PROJECT LIFE years', 'CASH IN FLOW …', 'ON STREAM FACTOR ', …
  Row 49         : [project_life, cash_inflow_per_day, onstream_factor, cash_inflow_year, …]
  Row 51         : 'TOTAL ISDL CAPEX $M', 'TOTAL OSBL CAPEX RATE', 'TOTAL OSBL CAPEX $M', 'TOTAL CAPEX $M'
  Row 52         : [isbl, osbl_rate, osbl_value, total_capex]
  Row 54         : 'THROUGHPUT NAMEPLATE  bbl/d', …, 'OPEX:LABOR COST $/bbl', …, 'OPEX: MAINTENANCE COST $/bbl', …
  Row 55         : [nameplate_bpd, throughput_mbbl, labor_per_bbl, total_labor, maint_per_bbl, total_maint, opex_total]
  Row 57         : 'SUSTAINING CAPEX $M/year', 'DEPRECIATION $M/year', 'TAX RATE', …
  Row 58         : [sustaining, depreciation, tax_rate, ebit, taxes, outflow, cashflow]
  Row 60         : 'DESCOUNT RATE', 'ANNUITY FACTOR', …
  Row 61         : [wacc, annuity_factor, pv, npv, irr]
  (pattern repeats every ~44 rows for subsequent cases)
"""

import os
import sys
import openpyxl
import yaml

# ---------------------------------------------------------------------------
# Paths (relative to this script's location)
# ---------------------------------------------------------------------------
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CAPEX_XLSX = os.path.join(
    SCRIPT_DIR, "..", "2. CAPEX Estimation", "CAPEX_Estimation.xlsx"
)
UNIT_PARAMS_OUT = os.path.join(SCRIPT_DIR, "unit_params.yaml")
CONFIG_OUT = os.path.join(SCRIPT_DIR, "config.yaml")


def _val(v):
    """Return float if numeric, else None."""
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load_all_rows(ws):
    """Return list of all rows as lists (values_only)."""
    return [list(row) for row in ws.iter_rows(values_only=True)]


def extract_lookup_table(rows):
    """
    Read the reference catalogue: rows from the 'Unit' header up to the first 'Case:' row.
    Returns dict keyed by unit_type.
    """
    units = {}
    header_found = False
    for row in rows:
        if not header_found:
            if row[0] == "Unit":
                header_found = True
            continue
        if row[0] == "Case:":
            break
        if row[0] is None:
            continue
        unit_type = str(row[0]).strip()
        units[unit_type] = {
            "capacity_unit": str(row[1]).strip() if row[1] else "",
            # col 2 = Cref, col 4 = n, col 5 = F_install, col 6 = BEC, col 7 = Direct Installed (base)
            "ref_capacity": _val(row[2]),
            "n": _val(row[4]),
            "f_install": _val(row[5]),
            "bec_at_cref_usdM": _val(row[6]),
            "ref_direct_installed_usdM": _val(row[7]),
            # col 10 = Total ISBL (today, site) at reference capacity.
            # This is what the per-case calculation block uses as "REF COST M$".
            # Formula: ISBL_case = ref_isbl_today × (C/C_ref)^n × cost_index
            "ref_isbl_today_usdM": _val(row[10]),
        }
    return units


def extract_global_params(rows):
    """
    Extract all named scalar parameters from the FIRST case block.
    Uses precise row-label matching on specific header strings.
    Returns dict of named params.
    """
    params = {}

    # State machine flags
    after_unit_header = False   # next data row has cost_index etc.
    after_project_life_header = False
    after_osbl_header = False
    after_throughput_header = False
    after_sustaining_header = False
    after_discount_header = False

    in_first_case = False

    for row in rows:
        c = row  # alias

        # --- Detect start of first case block ---
        if c[0] == "Case:" and not in_first_case:
            in_first_case = True
            continue

        if not in_first_case:
            continue

        # --- Stop after the first case's discount-rate data row is consumed ---
        # (second 'Case:' row means we've left the first case)
        if c[0] == "Case:" and in_first_case:
            break

        # --- Column headers for the unit table (first case) ---
        if c[1] == "PROCESSING UNITS (FROM USC PLAN)":
            after_unit_header = True
            continue

        # --- First unit data row: extract cost_index, indirect_factor, location_factor ---
        if after_unit_header and c[1] is not None and isinstance(c[1], str) \
                and c[0] is None and _val(c[2]) is not None:
            params["cost_index"] = _val(c[5])       # col F = TODAY COST INDEX
            params["indirect_factor"] = _val(c[6])  # col G = INDIRECT INDEX
            params["location_factor"] = _val(c[8])  # col I = LOCATION INDEX
            after_unit_header = False

        # --- Project life / cash inflow header ---
        if c[0] == "PROJECT LIFE years":
            after_project_life_header = True
            continue
        if after_project_life_header and isinstance(c[0], (int, float)):
            params["project_life"] = int(c[0])      # col A
            params["onstream_factor"] = _val(c[2])  # col C
            after_project_life_header = False

        # --- OSBL header ---
        if c[0] == "TOTAL ISDL CAPEX $M":
            after_osbl_header = True
            continue
        if after_osbl_header and isinstance(c[0], (int, float)):
            # c[0]=ISBL, c[1]=osbl_rate, c[2]=osbl_value, c[3]=total_capex
            params["osbl_factor"] = _val(c[1])      # e.g. 0.45
            after_osbl_header = False

        # --- Throughput / OPEX header ---
        if c[0] == "THROUGHPUT NAMEPLATE  bbl/d":
            after_throughput_header = True
            continue
        if after_throughput_header and isinstance(c[0], (int, float)):
            params["nameplate_capacity_bpd"] = int(c[0])   # col A
            params["opex_labor_per_bbl"] = _val(c[2])       # col C
            params["opex_maint_per_bbl"] = _val(c[4])       # col E
            after_throughput_header = False

        # --- Sustaining CAPEX / depreciation / tax header ---
        if c[0] == "SUSTAINING CAPEX $M/year":
            after_sustaining_header = True
            continue
        if after_sustaining_header and isinstance(c[0], (int, float)):
            # c[0]=sustaining, c[1]=depreciation, c[2]=tax_rate
            sustaining = _val(c[0])
            depreciation = _val(c[1])
            params["tax_rate"] = _val(c[2])
            # Derive sustaining_capex_pct later (need ISBL total)
            params["_sustaining_usdM"] = sustaining
            params["_depreciation_usdM"] = depreciation
            after_sustaining_header = False

        # --- Discount rate header ---
        if c[0] == "DESCOUNT RATE":
            after_discount_header = True
            continue
        if after_discount_header and isinstance(c[0], (int, float)):
            params["wacc"] = _val(c[0])             # col A = discount rate
            after_discount_header = False

    # --- Derive depreciation_years and sustaining_capex_pct ---
    # Re-scan for the FIRST case's ISBL total (row with 'TOTAL CAPEX:' in col 13)
    in_first = False
    for row in rows:
        if row[0] == "Case:" and not in_first:
            in_first = True
            continue
        if row[0] == "Case:" and in_first:
            break
        if in_first and row[12] in ("TOTAL CAPEX:", "SUM UNIT CAPEX:"):
            isbl = _val(row[13])
            sustaining = params.pop("_sustaining_usdM", None)
            if isbl and isbl > 0 and sustaining:
                params["sustaining_capex_pct"] = round(sustaining / isbl, 6)
        if in_first and row[0] == "TOTAL ISDL CAPEX $M":
            # next row has total_capex in col D (index 3)
            continue
        # total_capex row  (c[0]=ISBL, c[3]=TotalCAPEX)
        if in_first and isinstance(row[0], (int, float)) and row[0] > 1000 \
                and isinstance(row[3], (int, float)) and row[3] > 1000:
            total_capex = _val(row[3])
            depr = params.pop("_depreciation_usdM", None)
            if total_capex and depr and depr > 0:
                params["depreciation_years"] = round(total_capex / depr)

    return params


def main():
    if not os.path.exists(CAPEX_XLSX):
        print(f"[ERROR] CAPEX file not found: {CAPEX_XLSX}")
        sys.exit(1)

    # Copy to temp to avoid OneDrive / Excel file-lock
    import shutil, tempfile
    tmp = tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False)
    tmp.close()
    shutil.copy2(CAPEX_XLSX, tmp.name)
    try:
        wb = openpyxl.load_workbook(tmp.name, data_only=True)
        ws = wb["CAPEX LOOKUP"]
        rows = load_all_rows(ws)
        wb.close()
    finally:
        try:
            os.unlink(tmp.name)
        except Exception:
            pass

    print("Extracting unit lookup table …")
    units = extract_lookup_table(rows)
    print(f"  Found {len(units)} units: {list(units.keys())}")

    print("Extracting global scalar parameters …")
    global_params = extract_global_params(rows)

    # Recompute ref_isbl_today_usdM from the Direct Installed base × global
    # escalation factors.  This keeps accuracy even when the spreadsheet's
    # lookup-table col 10 (Total ISBL today) is stale because col 7 (Direct
    # Installed base) was manually updated without propagating the formula.
    ci  = global_params.get("cost_index",     1.0)
    ind = global_params.get("indirect_factor", 1.0)
    loc = global_params.get("location_factor", 1.0)
    for u in units.values():
        if u["ref_direct_installed_usdM"] is not None:
            u["ref_isbl_today_usdM"] = round(
                u["ref_direct_installed_usdM"] * ci * ind * loc, 4
            )

    # -----------------------------------------------------------------------
    # Write unit_params.yaml
    # -----------------------------------------------------------------------
    unit_yaml = []
    for name, u in units.items():
        unit_yaml.append({
            "unit_type": name,
            "capacity_unit": u["capacity_unit"],
            "ref_capacity": u["ref_capacity"],
            "n": u["n"],
            "f_install": u["f_install"],
            "bec_at_cref_usdM": u["bec_at_cref_usdM"],
            "ref_direct_installed_usdM": u["ref_direct_installed_usdM"],
            # Total ISBL at reference capacity (col 10 of lookup table).
            # This is the value used as "REF COST M$" in the per-case
            # calculation block: ISBL = ref_isbl_today × (C/C_ref)^n × cost_index
            "ref_isbl_today_usdM": u["ref_isbl_today_usdM"],
        })

    with open(UNIT_PARAMS_OUT, "w") as f:
        yaml.dump(
            unit_yaml,
            f,
            default_flow_style=False,
            sort_keys=False,
            allow_unicode=True,
        )
    print(f"  Written → {UNIT_PARAMS_OUT}")

    # -----------------------------------------------------------------------
    # Build full config with safe defaults for anything not yet parsed
    # -----------------------------------------------------------------------
    defaults = {
        "cost_index": 1.10,
        "indirect_factor": 1.35,
        "location_factor": 1.20,
        "osbl_factor": 0.45,          # OSBL as a FRACTION added on top of ISBL
        "sustaining_capex_pct": 0.0435,
        "depreciation_years": 20,
        "opex_labor_per_bbl": 1.0,
        "opex_maint_per_bbl": 4.0,
        "wacc": 0.09,
        "tax_rate": 0.30,
        "onstream_factor": 0.95,
        "project_life": 20,
        "nameplate_capacity_bpd": 200000,
    }
    # Clean up internal scratch keys before merging
    global_params.pop("_sustaining_usdM", None)
    global_params.pop("_depreciation_usdM", None)

    config = {**defaults, **{k: v for k, v in global_params.items() if v is not None}}

    with open(CONFIG_OUT, "w") as f:
        yaml.dump(config, f, default_flow_style=False, sort_keys=True, allow_unicode=True)
    print(f"  Written → {CONFIG_OUT}")

    print()
    print("Config values:")
    for k, v in sorted(config.items()):
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
