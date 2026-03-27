import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.abspath(__file__)))

from parse_usc import parse_usc_report
from capex import compute_capex_summary
from opex import compute_opex
from dcf import compute_annual_cashflow, compute_npv, compute_irr
import yaml

sample = os.path.join(os.path.dirname(__file__), "SampleData", "Greenfield Refinery-Plant Multiple Cases (3).xlsx")
cases = parse_usc_report(sample)
print("Cases found:", list(cases.keys()))
for cname, cd in cases.items():
    inflow = cd['cash_inflow_per_day']
    n_units = len(cd['units'])
    print(" ", cname, "| inflow:", round(inflow, 4) if inflow else None, "| units:", n_units)

# Load config
with open(os.path.join(os.path.dirname(__file__), "config.yaml")) as f:
    cfg = yaml.safe_load(f)
with open(os.path.join(os.path.dirname(__file__), "unit_params.yaml")) as f:
    unit_params = yaml.safe_load(f)

# Test full pipeline on Master Case
master = cases["Master Case"]
capex = compute_capex_summary(
    units=master["units"],
    unit_params=unit_params,
    cost_index=cfg["cost_index"],
    indirect_factor=cfg["indirect_factor"],
    location_factor=cfg["location_factor"],
    osbl_factor=cfg["osbl_factor"],
    sustaining_capex_pct=cfg["sustaining_capex_pct"],
    depreciation_years=int(cfg["depreciation_years"]),
)
print("\nMaster Case CAPEX:")
print("  ISBL:", round(capex["total_isbl_usdM"], 1), "| Total CAPEX:", round(capex["total_capex_usdM"], 1))
print("  Unmatched units:", capex["unmatched_units"])

opex = compute_opex(
    nameplate_capacity_bpd=cfg["nameplate_capacity_bpd"],
    onstream_factor=cfg["onstream_factor"],
    opex_labor_per_bbl=cfg["opex_labor_per_bbl"],
    opex_maint_per_bbl=cfg["opex_maint_per_bbl"],
)
print("  OPEX:", round(opex["total_opex_usdM"], 1))

cf = compute_annual_cashflow(
    cash_inflow_per_day=master["cash_inflow_per_day"],
    onstream_factor=cfg["onstream_factor"],
    total_opex_usdM=opex["total_opex_usdM"],
    sustaining_usdM=capex["sustaining_usdM"],
    depreciation_usdM=capex["depreciation_usdM"],
    tax_rate=cfg["tax_rate"],
)
print("  Annual Revenue:", round(cf["annual_revenue_usdM"], 1))
print("  Net CF:", round(cf["net_cf_usdM"], 1))

npv = compute_npv(cf["net_cf_usdM"], capex["total_capex_usdM"], cfg["wacc"], int(cfg["project_life"]))
irr = compute_irr(cf["net_cf_usdM"], capex["total_capex_usdM"], int(cfg["project_life"]))
print("  NPV:", round(npv, 1), "| IRR:", round(irr*100, 2) if irr else None, "%")
print("\nExpected from Excel: ISBL~7129, Total CAPEX~10337, NPV~2764, IRR~12.6%")
