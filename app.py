"""
app.py
------
Streamlit dashboard: Refinery Investment Analysis POC

Run with:
    streamlit run app.py

Workflow:
  1. Upload a USC Plan Excel report (or use the bundled sample)
  2. The app parses all cases from the 'Capacities and Calculations' sheet
  3. For each case: computes CAPEX → OPEX → DCF → NPV / IRR
  4. Displays results table + 4 interactive charts

All numerical parameters are exposed in the sidebar and can be overridden
at runtime without touching any code.
"""

import os
import yaml
import streamlit as st
import pandas as pd

from parse_usc import parse_usc_report
from capex import compute_capex_summary
from opex import compute_opex
from dcf import (
    compute_annual_cashflow,
    compute_npv,
    compute_irr,
    annual_cashflow_profile,
    npv_vs_wacc,
)
from charts import (
    profit_capex_chart,
    npv_irr_chart,
    scenario_waterfall,
    annual_cashflow_chart,
    npv_sensitivity_heatmap,
)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(SCRIPT_DIR, "config.yaml")
UNIT_PARAMS_PATH = os.path.join(SCRIPT_DIR, "unit_params.yaml")
SAMPLE_DATA_PATH = os.path.join(
    SCRIPT_DIR,
    "SampleData",
    "Greenfield Refinery-Plant Multiple Cases (3).xlsx",
)


@st.cache_data
def _load_config(mtime: float):
    with open(CONFIG_PATH) as f:
        return yaml.safe_load(f)


@st.cache_data
def _load_unit_params(mtime: float):
    with open(UNIT_PARAMS_PATH) as f:
        return yaml.safe_load(f)


# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Refinery Investment Analysis",
    page_icon="🛢️",
    layout="wide",
)
st.title("🛢️ Refinery Investment Analysis — POC")
st.caption(
    "Automated NPV / IRR from USC Plan output.  "
    "All parameters can be overridden in the sidebar."
)

# ---------------------------------------------------------------------------
# Load defaults from YAML
# ---------------------------------------------------------------------------
defaults = _load_config(os.path.getmtime(CONFIG_PATH))
unit_params = _load_unit_params(os.path.getmtime(UNIT_PARAMS_PATH))

# ---------------------------------------------------------------------------
# Sidebar — all named parameters
# ---------------------------------------------------------------------------
st.sidebar.header("⚙️ Parameters")

with st.sidebar.expander("CAPEX Factors", expanded=True):
    cost_index = st.number_input(
        "Cost index (today vs. reference year)",
        value=float(defaults.get("cost_index", 1.10)),
        min_value=0.5, max_value=3.0, step=0.01,
        help="Escalation multiplier applied to reference direct installed costs.",
    )
    indirect_factor = st.number_input(
        "Indirect factor (direct → direct+indirect)",
        value=float(defaults.get("indirect_factor", 1.35)),
        min_value=1.0, max_value=2.0, step=0.01,
        help="Converts direct installed cost to include indirect costs.",
    )
    location_factor = st.number_input(
        "Location factor (EU = 1.20)",
        value=float(defaults.get("location_factor", 1.20)),
        min_value=0.5, max_value=2.5, step=0.01,
        help="Site-specific multiplier (e.g. 1.0 = US Gulf Coast, 1.2 = EU).",
    )
    osbl_factor = st.number_input(
        "OSBL factor (fraction added on top of ISBL)",
        value=float(defaults.get("osbl_factor", 0.45)),
        min_value=0.0, max_value=1.5, step=0.01,
        help="Off-sites & utilities as a fraction of total ISBL (e.g. 0.45 = +45%).",
    )

with st.sidebar.expander("OPEX Parameters", expanded=True):
    nameplate_capacity_bpd = st.number_input(
        "Nameplate capacity (bbl/day)",
        value=int(defaults.get("nameplate_capacity_bpd", 200000)),
        min_value=10000, max_value=1000000, step=10000,
        help="Design throughput used for OPEX estimation.",
    )
    onstream_factor = st.slider(
        "On-stream factor (availability)",
        value=float(defaults.get("onstream_factor", 0.95)),
        min_value=0.5, max_value=1.0, step=0.01,
        help="Fraction of calendar time the refinery operates (e.g. 0.95 = 95%).",
    )
    opex_labor_per_bbl = st.number_input(
        "Labour OPEX ($/bbl)",
        value=float(defaults.get("opex_labor_per_bbl", 1.0)),
        min_value=0.0, max_value=20.0, step=0.1,
    )
    opex_maint_per_bbl = st.number_input(
        "Maintenance OPEX ($/bbl)",
        value=float(defaults.get("opex_maint_per_bbl", 4.0)),
        min_value=0.0, max_value=20.0, step=0.1,
    )
    sustaining_capex_pct = st.number_input(
        "Sustaining CAPEX (% of ISBL / yr)",
        value=float(defaults.get("sustaining_capex_pct", 0.0435)) * 100,
        min_value=0.0, max_value=20.0, step=0.1,
        help="Annual sustaining / turnaround CAPEX as a % of total ISBL.",
        format="%.2f",
    ) / 100.0

with st.sidebar.expander("DCF Parameters", expanded=True):
    depreciation_years = st.number_input(
        "Depreciation life (years)",
        value=int(defaults.get("depreciation_years", 20)),
        min_value=5, max_value=50, step=1,
    )
    project_life = st.number_input(
        "Project life / DCF horizon (years)",
        value=int(defaults.get("project_life", 20)),
        min_value=5, max_value=50, step=1,
    )
    wacc = st.slider(
        "WACC / Discount rate (%)",
        value=float(defaults.get("wacc", 0.09)) * 100,
        min_value=1.0, max_value=30.0, step=0.5,
        help="Weighted Average Cost of Capital used for NPV discounting.",
    ) / 100.0
    tax_rate = st.slider(
        "Tax rate (%)",
        value=float(defaults.get("tax_rate", 0.30)) * 100,
        min_value=0.0, max_value=60.0, step=1.0,
    ) / 100.0

# ---------------------------------------------------------------------------
# File input
# ---------------------------------------------------------------------------
st.subheader("1. Load USC Plan Report")

use_sample = st.checkbox("Use bundled sample data", value=True)

uploaded_file = None
if not use_sample:
    uploaded_file = st.file_uploader(
        "Upload USC Plan Excel file (.xlsx)",
        type=["xlsx"],
        help="Upload the exported 'Greenfield Refinery' multi-case Excel from USC Plan.",
    )

# ---------------------------------------------------------------------------
# Parse & calculate
# ---------------------------------------------------------------------------
if use_sample or uploaded_file is not None:

    # ---- Parse -----------------------------------------------------------
    try:
        if use_sample:
            cases_raw = parse_usc_report(SAMPLE_DATA_PATH)
        else:
            import tempfile
            with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
                tmp.write(uploaded_file.read())
                tmp_path = tmp.name
            cases_raw = parse_usc_report(tmp_path)
            os.unlink(tmp_path)
    except Exception as exc:
        st.error(f"❌ Failed to parse Excel file: {exc}")
        st.stop()

    st.success(f"✅ Loaded {len(cases_raw)} cases: {', '.join(cases_raw.keys())}")

    # ---- Compute for each case -------------------------------------------
    st.subheader("2. Results")

    all_results = []
    case_detail = {}

    for case_name, case_data in cases_raw.items():
        cash_inflow_per_day = case_data["cash_inflow_per_day"]
        units = case_data["units"]

        if not cash_inflow_per_day or cash_inflow_per_day <= 0:
            st.warning(f"Skipping '{case_name}': no Cash In Flow value.")
            continue

        # CAPEX
        capex = compute_capex_summary(
            units=units,
            unit_params=unit_params,
            cost_index=cost_index,
            indirect_factor=indirect_factor,
            location_factor=location_factor,
            osbl_factor=osbl_factor,
            sustaining_capex_pct=sustaining_capex_pct,
            depreciation_years=int(depreciation_years),
        )

        # OPEX
        opex = compute_opex(
            nameplate_capacity_bpd=nameplate_capacity_bpd,
            onstream_factor=onstream_factor,
            opex_labor_per_bbl=opex_labor_per_bbl,
            opex_maint_per_bbl=opex_maint_per_bbl,
        )

        # Annual cash flow
        cf = compute_annual_cashflow(
            cash_inflow_per_day=cash_inflow_per_day,
            onstream_factor=onstream_factor,
            total_opex_usdM=opex["total_opex_usdM"],
            sustaining_usdM=capex["sustaining_usdM"],
            depreciation_usdM=capex["depreciation_usdM"],
            tax_rate=tax_rate,
        )

        # NPV / IRR
        npv = compute_npv(
            net_cf_usdM=cf["net_cf_usdM"],
            total_capex_usdM=capex["total_capex_usdM"],
            wacc=wacc,
            project_life=int(project_life),
        )
        irr = compute_irr(
            net_cf_usdM=cf["net_cf_usdM"],
            total_capex_usdM=capex["total_capex_usdM"],
            project_life=int(project_life),
        )

        # Profile for charts
        profile = annual_cashflow_profile(
            net_cf_usdM=cf["net_cf_usdM"],
            total_capex_usdM=capex["total_capex_usdM"],
            wacc=wacc,
            project_life=int(project_life),
        )
        wacc_sensitivity = npv_vs_wacc(
            net_cf_usdM=cf["net_cf_usdM"],
            total_capex_usdM=capex["total_capex_usdM"],
            project_life=int(project_life),
        )

        all_results.append({
            "case_name": case_name,
            "npv_usdM": round(npv, 1),
            "irr_pct": round(irr * 100, 2) if irr is not None else None,
            "total_capex_usdM": round(capex["total_capex_usdM"], 1),
            "total_isbl_usdM": round(capex["total_isbl_usdM"], 1),
            "annual_revenue_usdM": round(cf["annual_revenue_usdM"], 1),
            "total_opex_usdM": round(opex["total_opex_usdM"], 1),
            "sustaining_usdM": round(capex["sustaining_usdM"], 1),
            "taxes_usdM": round(cf["taxes_usdM"], 1),
            "net_cf_usdM": round(cf["net_cf_usdM"], 1),
            "cash_inflow_per_day": cash_inflow_per_day,
        })

        case_detail[case_name] = {
            "cf_data": cf,
            "capex": capex,
            "npv_usdM": npv,
            "profile": profile,
            "npv_wacc_series": wacc_sensitivity,
            "unmatched_units": capex["unmatched_units"],
        }

    # ---- Summary table ---------------------------------------------------
    df_summary = pd.DataFrame(all_results)

    def _fmt(col, fmt=",.0f", suffix=""):
        return df_summary[col].apply(
            lambda v: f"${v:{fmt}}{suffix}" if v is not None else "—"
        )

    display_df = pd.DataFrame({
        "Case": df_summary["case_name"],
        "Profit ($M/day)": df_summary["cash_inflow_per_day"].apply(lambda v: f"${v:.2f}"),
        "Total CAPEX ($M)": _fmt("total_capex_usdM"),
        "NPV ($M)": df_summary["npv_usdM"].apply(lambda v: f"${v:,.0f}"),
        "IRR (%)": df_summary["irr_pct"].apply(
            lambda v: f"{v:.1f}%" if v is not None else "—"
        ),
        "ISBL ($M)": _fmt("total_isbl_usdM"),
        "Annual Revenue ($M)": _fmt("annual_revenue_usdM"),
        "OPEX ($M)": _fmt("total_opex_usdM"),
        "Taxes ($M)": _fmt("taxes_usdM"),
        "Annual Net CF ($M)": _fmt("net_cf_usdM"),
    })

    st.dataframe(display_df, width='stretch', hide_index=True)

    # ---- Warnings about unmatched units ----------------------------------
    for case_name, detail in case_detail.items():
        if detail["unmatched_units"]:
            st.warning(
                f"⚠️ **{case_name}**: the following USC Plan units have no CAPEX"
                f" lookup entry and are excluded from CAPEX: "
                f"{', '.join(detail['unmatched_units'])}"
            )

    # =========================================================================
    # Charts
    # =========================================================================
    st.subheader("3. Visualisations")

    # ---- Chart 1a & 1b: Summary metrics — two stacked charts -------------
    st.markdown("#### Summary Metrics by Case")
    st.plotly_chart(profit_capex_chart(all_results), width='stretch')
    st.plotly_chart(npv_irr_chart(all_results), width='stretch')

    # ---- Chart 4: NPV Sensitivity Heatmap ----------------------------------
    st.markdown("#### NPV Sensitivity by Discount Rate")
    npv_wacc_data = [
        {"case_name": cn, "npv_wacc_series": d["npv_wacc_series"]}
        for cn, d in case_detail.items()
    ]
    fig_wacc = npv_sensitivity_heatmap(npv_wacc_data, current_wacc=wacc)
    st.plotly_chart(fig_wacc, width='stretch')

    # ---- Charts 2 & 3: per-case waterfall + cash flow profile
    st.markdown("#### Per-Case Detail")
    case_names = list(case_detail.keys())
    selected_case = st.selectbox("Select case", case_names, index=0)

    detail = case_detail[selected_case]
    result = next(r for r in all_results if r["case_name"] == selected_case)

    col3, col4 = st.columns(2)
    with col3:
        fig_wf = scenario_waterfall(
            case_name=selected_case,
            cf_data=detail["cf_data"],
            total_capex_usdM=result["total_capex_usdM"],
            npv_usdM=result["npv_usdM"],
            wacc=wacc,
            project_life=int(project_life),
        )
        st.plotly_chart(fig_wf, width='stretch')
    with col4:
        fig_cf = annual_cashflow_chart(selected_case, detail["profile"])
        st.plotly_chart(fig_cf, width='stretch')

    # ---- CAPEX breakdown table (expandable) ------------------------------
    with st.expander(f"CAPEX unit breakdown — {selected_case}"):
        unit_rows = []
        for u in detail["capex"]["unit_details"]:
            unit_rows.append({
                "Unit": u["unit_name"],
                "Capacity (kbbl/d)": f"{u['capacity_kbpd']:.2f}" if u["capacity_kbpd"] else "—",
                "ISBL ($M)": f"${u['isbl_usdM']:,.1f}" if u["isbl_usdM"] else "—",
                "Matched": "✓" if u["matched"] else "✗",
                "Warning": u.get("warning") or "",
            })
        st.dataframe(pd.DataFrame(unit_rows), width='stretch', hide_index=True)

else:
    st.info("Upload a USC Plan Excel file or tick 'Use bundled sample data' to begin.")

# ---------------------------------------------------------------------------
# Unit pricing reference table (always visible)
# ---------------------------------------------------------------------------
st.divider()
st.subheader("4. Unit Pricing Reference")
st.caption(
    "These are the reference costs loaded from `unit_params.yaml`. "
    "Re-run `extract_params.py` after updating `CAPEX_Estimation.xlsx` to refresh."
)

_up = _load_unit_params(os.path.getmtime(UNIT_PARAMS_PATH))
_up_rows = []
for u in _up:
    _up_rows.append({
        "Unit": u["unit_type"],
        "Capacity Unit": u.get("capacity_unit", ""),
        "Ref Capacity (kbbl/d)": round(u["ref_capacity"] / 1000, 3) if u.get("ref_capacity") else None,
        "n (exponent)": u.get("n"),
        "F install": u.get("f_install"),
        "BEC @ Cref ($M)": u.get("bec_at_cref_usdM"),
        "Ref Direct Installed ($M)": u.get("ref_direct_installed_usdM"),
        "Ref ISBL Today ($M)": u.get("ref_isbl_today_usdM"),
    })

st.dataframe(pd.DataFrame(_up_rows), width='stretch', hide_index=True)

