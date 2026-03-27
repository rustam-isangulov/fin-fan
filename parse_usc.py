"""
parse_usc.py
------------
Parses the 'Capacities and Calculations' sheet of a USC Plan Excel report.

Sheet structure (columns alternate: odd = case values, even = status flags):
  Row 5  (0-indexed row 4): Case names in cols E, G, I, K, …  (col index 4,6,8,…)
  Row 8  (0-indexed row 7): Objective Function (Cash In Flow $M/day) per case
  Rows 11-29               : Process unit capacity utilisation values (kbbl/d)
                             Col C = unit name, col D = capacity name,
                             case values start at col E (index 4), then G, I, …

Returns:
    dict keyed by case_name → {
        "cash_inflow_per_day": float ($M/day),
        "units": { unit_name: capacity_kbpd }   # only units with capacity > 0
    }

Usage:
    from parse_usc import parse_usc_report
    cases = parse_usc_report("path/to/file.xlsx")
"""

import os
import shutil
import tempfile
import openpyxl


# The sheet we read
SHEET_NAME = "Capacities and Calculations"

# Row labels we look for (0-indexed row numbers are unpredictable across files,
# so we match by cell content instead)
_OBJECTIVE_LABEL = "Objective Function"
_CASE_NAME_LABEL = "Case Name"
_UNIT_SECTION_LABEL = "Process Unit Capacity Utilization Values"


def _col_indices(row):
    """
    Given a row list, return (case_col_indices, value_columns) where
    case_col_indices are the column positions (0-based) with non-None, non-empty
    string values (skipping 'Model Name', 'Case Name', etc.).
    """
    # Case name columns are every other column starting from index 4 (col E)
    # We detect them as the columns that have string case-name values.
    cols = []
    for i, v in enumerate(row):
        if i < 4:
            continue
        if isinstance(v, str) and v.strip():
            cols.append(i)
    return cols


def parse_usc_report(filepath: str) -> dict:
    """
    Parse USC Plan Excel export and return per-case investment data.

    Parameters
    ----------
    filepath : str
        Absolute path to the .xlsx file.

    Returns
    -------
    dict  { case_name: { "cash_inflow_per_day": float, "units": {name: kbpd} } }
    """
    # Copy to temp to avoid permission issues with OneDrive-locked files
    tmp = tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False)
    tmp.close()
    shutil.copy2(filepath, tmp.name)

    try:
        wb = openpyxl.load_workbook(tmp.name, data_only=True, read_only=True)
        if SHEET_NAME not in wb.sheetnames:
            raise ValueError(f"Sheet '{SHEET_NAME}' not found. Available: {wb.sheetnames}")
        ws = wb[SHEET_NAME]
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        wb.close()
    finally:
        try:
            os.unlink(tmp.name)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Step 1: Locate the "Case Name" row → extract case names + their
    #         column indices.
    # The row has:  col[3]="Case Name", col[4]=case1, col[6]=case2, …
    # (odd-indexed cols from 4 onward hold case values; even cols hold
    #  status flags like '+', ',' which we skip)
    # ------------------------------------------------------------------
    case_cols = []      # column indices (0-based) holding case values
    case_names = []

    for row in rows:
        # Match on col D (index 3) == 'Case Name'
        if len(row) > 3 and str(row[3]).strip() == "Case Name":
            i = 4
            while i < len(row):
                v = row[i]
                if isinstance(v, str) and v.strip():
                    case_cols.append(i)
                    case_names.append(v.strip())
                i += 2
            break

    if not case_names:
        # Fallback: search any column
        for row in rows:
            for ci, v in enumerate(row):
                if str(v).strip() == "Case Name":
                    j = ci + 2
                    while j < len(row):
                        val = row[j]
                        if isinstance(val, str) and val.strip():
                            case_cols.append(j)
                            case_names.append(val.strip())
                        j += 2
                    break
            if case_names:
                break

    if not case_names:
        raise ValueError(
            "Could not find 'Case Name' row in the 'Capacities and Calculations' sheet. "
            "Ensure the sheet exists and has the expected layout."
        )

    # ------------------------------------------------------------------
    # Step 2: Locate the "Objective Function" row → one value per case
    # ------------------------------------------------------------------
    cash_inflow_per_case = {}
    for row in rows:
        if len(row) > 3 and str(row[3]).strip() == "Objective Function":
            for name, ci in zip(case_names, case_cols):
                cash_inflow_per_case[name] = _safe_float(row[ci])
            break

    # ------------------------------------------------------------------
    # Step 3: Collect process-unit rows.
    # Section header: row[1] == "Process Unit Capacity Utilization Values"
    # Unit data rows: row[3] = unit name, case values at case_cols positions.
    # The sub-header row inside the section has row[3] == "Process Unit".
    # Section ends at row[1] == "Non-Capacity Calculation Values".
    # ------------------------------------------------------------------
    in_unit_section = False
    unit_data = {name: {} for name in case_names}

    for row in rows:
        c1 = str(row[1]).strip() if row[1] is not None else ""

        # Detect section start
        if _UNIT_SECTION_LABEL in c1:
            in_unit_section = True
            continue

        # Detect section end
        if in_unit_section and "Non-Capacity" in c1:
            in_unit_section = False
            continue

        if not in_unit_section:
            continue

        # Skip header / label rows within section
        unit_name = row[3] if len(row) > 3 else None
        if unit_name is None or not isinstance(unit_name, str) or not unit_name.strip():
            continue
        if unit_name.strip() in ("Process Unit", "UoM", "kbbl/d", ""):
            continue

        unit_name = unit_name.strip()
        for case_name, ci in zip(case_names, case_cols):
            val = _safe_float(row[ci]) if ci < len(row) else None
            if val is not None and val > 0:
                unit_data[case_name][unit_name] = val

    # ------------------------------------------------------------------
    # Step 4: Assemble result
    # ------------------------------------------------------------------
    result = {}
    for name in case_names:
        result[name] = {
            "cash_inflow_per_day": cash_inflow_per_case.get(name),
            "units": unit_data[name],
        }

    return result


def _safe_float(v):
    """Return float or None."""
    try:
        f = float(v)
        return f if f == f else None  # filter NaN
    except (TypeError, ValueError):
        return None
