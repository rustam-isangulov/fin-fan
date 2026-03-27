"""
charts.py
---------
Plotly figure builders for the investment decision dashboard.

All functions return a plotly.graph_objects.Figure that can be passed directly
to st.plotly_chart().
"""

from __future__ import annotations
import plotly.graph_objects as go
import plotly.express as px
import pandas as pd


# ---------------------------------------------------------------------------
# 1a. Profit ($M/day) vs Total CAPEX ($M) per case
# ---------------------------------------------------------------------------

def profit_capex_chart(cases_results: list[dict]) -> go.Figure:
    df = pd.DataFrame(cases_results)
    fig = go.Figure()

    fig.add_trace(go.Bar(
        name="Profit ($M/day)",
        x=df["case_name"],
        y=df["cash_inflow_per_day"],
        marker_color="#f39c12",
        text=df["cash_inflow_per_day"].apply(lambda v: f"${v:.2f}"),
        textposition="outside",
        yaxis="y1",
        offsetgroup=0,
    ))

    fig.add_trace(go.Bar(
        name="Total CAPEX ($M)",
        x=df["case_name"],
        y=df["total_capex_usdM"],
        marker_color="#8e44ad",
        text=df["total_capex_usdM"].apply(lambda v: f"${v:,.0f}M"),
        textposition="outside",
        yaxis="y2",
        offsetgroup=1,
    ))

    fig.update_layout(
        title="Profit vs. Total CAPEX by Case",
        barmode="group",
        xaxis_title="",
        yaxis=dict(title="Profit ($M/day)", side="left"),
        yaxis2=dict(title="Total CAPEX ($M)", side="right", overlaying="y", showgrid=False),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        height=400,
    )
    return fig


# ---------------------------------------------------------------------------
# 1b. NPV ($M) and IRR (%) per case
# ---------------------------------------------------------------------------

def npv_irr_chart(cases_results: list[dict]) -> go.Figure:
    df = pd.DataFrame(cases_results)
    colors_npv = ["#2ecc71" if v >= 0 else "#e74c3c" for v in df["npv_usdM"]]
    fig = go.Figure()

    fig.add_trace(go.Bar(
        name="NPV ($M)",
        x=df["case_name"],
        y=df["npv_usdM"],
        marker_color=colors_npv,
        text=df["npv_usdM"].apply(lambda v: f"${v:,.0f}M"),
        textposition="outside",
        yaxis="y1",
        offsetgroup=0,
    ))

    df_irr = df[df["irr_pct"].notna()].copy()
    fig.add_trace(go.Bar(
        name="IRR (%)",
        x=df_irr["case_name"],
        y=df_irr["irr_pct"],
        marker_color="#3498db",
        text=df_irr["irr_pct"].apply(lambda v: f"{v:.1f}%"),
        textposition="outside",
        yaxis="y2",
        offsetgroup=1,
    ))

    fig.add_hline(y=0, line_dash="dash", line_color="grey", line_width=1)

    fig.update_layout(
        title="NPV & IRR by Case",
        barmode="group",
        xaxis_title="",
        yaxis=dict(title="NPV ($M)", side="left"),
        yaxis2=dict(title="IRR (%)", side="right", overlaying="y", showgrid=False),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        height=400,
    )
    return fig


# ---------------------------------------------------------------------------
# 2. Present-value waterfall (Revenue → costs → CAPEX → NPV)
# ---------------------------------------------------------------------------

def _af(r: float, n: int) -> float:
    """Annuity factor helper."""
    if r == 0:
        return float(n)
    return (1 - (1 + r) ** (-n)) / r


def _fmt(v: float) -> str:
    sign = "+" if v >= 0 else "-"
    mag = abs(v)
    return f"{sign}${mag/1000:.2f}B" if mag >= 1000 else f"{sign}${mag:,.0f}M"


def scenario_waterfall(
    case_name: str,
    cf_data: dict,
    total_capex_usdM: float,
    npv_usdM: float,
    wacc: float,
    project_life: int,
) -> go.Figure:
    """
    Present-value waterfall: every annual cash-flow component is multiplied by
    the annuity factor so that all bars are in PV terms and add up exactly to NPV.

    Layout:
      PV Revenue  (absolute, from 0)
      PV OPEX     (relative, negative)
      PV Sust.    (relative, negative)
      PV Taxes    (relative, negative)
      PV Net CF   (total)
      CAPEX       (relative, negative)
      NPV         (total)

    Parameters
    ----------
    cf_data      : dict from dcf.compute_annual_cashflow
    total_capex_usdM : initial lump-sum investment
    npv_usdM     : pre-computed NPV (used only for the label; the waterfall
                   derives its own total which matches this exactly)
    wacc         : discount rate (decimal)
    project_life : DCF horizon in years
    """
    af = _af(wacc, project_life)

    pv_rev  =  cf_data["annual_revenue_usdM"] * af
    pv_opex = -cf_data["total_opex_usdM"]     * af
    pv_sust = -cf_data["sustaining_usdM"]     * af
    pv_tax  = -cf_data["taxes_usdM"]          * af
    # pv_rev + pv_opex + pv_sust + pv_tax = net_cf * af = npv + capex
    pv_net_cf = pv_rev + pv_opex + pv_sust + pv_tax  # for labels
    capex_bar = -total_capex_usdM                      # lump-sum, already in PV
    # npv total = pv_net_cf + capex_bar (Plotly sums all relative bars + absolute)

    x = ["PV Revenue", "PV OPEX", "PV Sustaining", "PV Taxes",
         "PV Net CF", "Initial CAPEX", "NPV"]
    y = [pv_rev, pv_opex, pv_sust, pv_tax, 0, capex_bar, 0]
    m = ["absolute", "relative", "relative", "relative", "total", "relative", "total"]

    # Compute the running cumulative for labels on total bars
    label_vals = [
        pv_rev,
        pv_opex,
        pv_sust,
        pv_tax,
        pv_net_cf,          # label for PV Net CF total
        capex_bar,
        npv_usdM,           # label for NPV total
    ]
    text = [_fmt(v) for v in label_vals]

    fig = go.Figure(go.Waterfall(
        name="Waterfall",
        orientation="v",
        measure=m,
        x=x,
        y=y,
        text=text,
        textposition="outside",
        connector={"line": {"color": "rgb(120,120,120)", "dash": "dot"}},
        decreasing={"marker": {"color": "#e74c3c"}},
        increasing={"marker": {"color": "#2ecc71"}},
        totals={"marker": {"color": "#3498db"}},
    ))
    fig.add_hline(y=0, line_dash="dash", line_color="grey", line_width=1)
    fig.update_layout(
        title=(
            f"Value Decomposition (PV @ {wacc*100:.1f}%, {project_life}yr) — {case_name}"
        ),
        yaxis_title="Present Value ($M)",
        height=480,
        showlegend=False,
        annotations=[{
            "text": "All annual values multiplied by annuity factor → comparable PV terms",
            "xref": "paper", "yref": "paper",
            "x": 0, "y": -0.12,
            "showarrow": False,
            "font": {"size": 10, "color": "grey"},
        }],
    )
    return fig


# ---------------------------------------------------------------------------
# 3. Annual cash-flow profile (bar + cumulative line)
# ---------------------------------------------------------------------------

def annual_cashflow_chart(case_name: str, profile: list[dict]) -> go.Figure:
    """
    Parameters
    ----------
    case_name : label for chart title
    profile   : list of dicts from dcf.annual_cashflow_profile
    """
    df = pd.DataFrame(profile)

    fig = go.Figure()

    # Bar: nominal cash flow per year
    fig.add_trace(go.Bar(
        x=df["year"],
        y=df["nominal_cf_usdM"],
        name="Annual CF (nominal)",
        marker_color=[
            "#e74c3c" if v < 0 else "#2ecc71" for v in df["nominal_cf_usdM"]
        ],
        yaxis="y",
        opacity=0.7,
    ))

    # Line: cumulative nominal
    fig.add_trace(go.Scatter(
        x=df["year"],
        y=df["cumulative_nominal_usdM"],
        name="Cumulative CF",
        mode="lines+markers",
        line={"color": "#f39c12", "width": 2},
        yaxis="y",
    ))

    # Line: cumulative PV
    fig.add_trace(go.Scatter(
        x=df["year"],
        y=df["cumulative_pv_usdM"],
        name="Cumulative PV",
        mode="lines+markers",
        line={"color": "#9b59b6", "width": 2, "dash": "dot"},
        yaxis="y",
    ))

    fig.add_hline(y=0, line_dash="dash", line_color="grey")

    fig.update_layout(
        title=f"20-Year Cash Flow Profile — {case_name}",
        xaxis_title="Year",
        yaxis_title="$M",
        legend={"orientation": "h", "y": -0.2},
        height=450,
        barmode="relative",
    )
    return fig


# ---------------------------------------------------------------------------
# 4. NPV sensitivity heatmap — cases × WACC scenarios
# ---------------------------------------------------------------------------

def npv_sensitivity_heatmap(case_results: list[dict], current_wacc: float) -> go.Figure:
    """
    Heatmap: cases (rows) vs. WACC scenarios (columns), cells coloured by NPV.

    Parameters
    ----------
    case_results  : list of {case_name, npv_wacc_series}
                    where npv_wacc_series = [{wacc_pct, npv_usdM}, …]
    current_wacc  : the base-case WACC (decimal) — shown as a highlighted column.
    """
    display_rates = [5, 7, 9, 11, 13, 15, 18, 21, 25]
    # Use integer indices for x so that add_shape coordinates work correctly.
    # Categorical string axes break numeric shape positioning.
    x_indices = list(range(len(display_rates)))
    x_labels  = [f"{r}%" for r in display_rates]

    case_names  = [cr["case_name"] for cr in case_results]
    npv_matrix  = []
    text_matrix = []

    for cr in case_results:
        # Round wacc_pct to nearest int to handle float precision (e.g. 9.000000001)
        series = {round(d["wacc_pct"]): d["npv_usdM"] for d in cr["npv_wacc_series"]}
        row      = [series.get(r) for r in display_rates]
        text_row = [f"${v:,.0f}M" if v is not None else "—" for v in row]
        npv_matrix.append(row)
        text_matrix.append(text_row)

    # Symmetric colour scale so white = NPV 0 (breakeven)
    flat    = [v for row in npv_matrix for v in row if v is not None]
    abs_max = max(abs(min(flat)), abs(max(flat))) if flat else 1

    # Index of the column closest to the current sidebar WACC
    current_idx = min(
        x_indices,
        key=lambda i: abs(display_rates[i] - current_wacc * 100),
    )

    fig = go.Figure(go.Heatmap(
        z=npv_matrix,
        x=x_indices,          # numeric — essential for shape alignment
        y=case_names,
        text=text_matrix,
        texttemplate="%{text}",
        textfont={"size": 11},
        colorscale=[
            [0.0,  "#c0392b"],  # deep red   (most negative)
            [0.45, "#f1948a"],  # light red
            [0.5,  "#ffffff"],  # white       (NPV = 0)
            [0.55, "#82e0aa"],  # light green
            [1.0,  "#1e8449"],  # deep green  (most positive)
        ],
        zmin=-abs_max,
        zmax=abs_max,
        zmid=0,
        colorbar=dict(title="NPV ($M)", tickformat=",.0f"),
        hovertemplate=(
            "<b>%{y}</b><br>"
            "WACC: %{x}<br>"
            "NPV: %{text}<extra></extra>"
        ),
    ))

    # Highlight the current-WACC column with a dotted rectangle.
    # Numeric x0/x1 align perfectly because x-axis is numeric.
    fig.add_shape(
        type="rect",
        x0=current_idx - 0.5,
        x1=current_idx + 0.5,
        y0=-0.5,
        y1=len(case_names) - 0.5,
        line=dict(color="#2c3e50", width=2, dash="dot"),
        fillcolor="rgba(0,0,0,0)",
    )

    # Add annotation label above the current-WACC column
    fig.add_annotation(
        x=current_idx,
        y=-0.7,
        text=f"↑ base WACC",
        showarrow=False,
        font=dict(size=10, color="#2c3e50"),
        yref="paper",
        yanchor="top",
    )

    fig.update_xaxes(
        tickmode="array",
        tickvals=x_indices,
        ticktext=x_labels,
        title_text="Discount Rate (WACC)",
    )
    fig.update_layout(
        title=f"NPV Sensitivity — all cases vs. WACC  (base = {current_wacc*100:.1f}%)",
        yaxis=dict(autorange="reversed"),
        height=max(300, 56 * len(case_names) + 120),
        margin=dict(l=180, b=60),
    )
    return fig
