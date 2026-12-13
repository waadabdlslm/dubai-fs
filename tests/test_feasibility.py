import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from feasibility import Assumptions, cash_flows, read_excel_model, summary  # noqa: E402

EXCEL = ROOT / "model" / "jvc_fs_model.xlsx"

BASE = Assumptions(
    sellable_area_m2=20_000, built_up_multiplier=1.25, land_price_per_m2_plot=12_500, plot_ratio=6.25,
    land_payment_month=0,  # built-up 25,000 m², plot 4,000 m², land 50m
    construction_cost_per_m2=4_800, construction_escalation=0.045,  # 120m before escalation
    construction_start=6, construction_months=30,  # handover in month 36
    sale_price_per_m2=12_000, sales_start=3, sales_months=40,
    deposit=0.10, during_construction=0.50, on_handover=0.40,
    soft_cost_rate=0.10, contingency_rate=0.05, marketing_rate=0.03, commission_rate=0.02,
    sales_curve=((3, 0.5), (12, 0.9)),
)


@pytest.mark.parametrize("sales_start, sales_months, sales_curve", [
    (3, 40, ((3, 0.5), (12, 0.9))),  # front-loaded off-plan sales running past handover
    (3, 40, ()),                     # the same, sold evenly
    (0, 1, ()),                      # everything sold in month 0, before construction starts
    (35, 1, ()),                     # sold in the last month before handover: one instalment, at handover
    (30, 12, ((3, 0.5),)),           # sales spanning handover
    (40, 5, ()),                     # all sold after handover: paid in full at sale
])
def test_sales_receipts_equal_sellable_area_times_price(sales_start, sales_months, sales_curve):
    a = replace(BASE, sales_start=sales_start, sales_months=sales_months, sales_curve=sales_curve)
    assert cash_flows(a)["sales_receipts"].sum() == pytest.approx(a.sellable_area_m2 * a.sale_price_per_m2)


def test_sales_curve_hits_its_points():
    # marketing is a fixed share of the value sold each month, so it traces the sales curve
    marketing = cash_flows(BASE)["marketing"].to_numpy()
    sold_share = np.cumsum(marketing[BASE.sales_start:]) / marketing.sum()
    assert sold_share[2] == pytest.approx(0.5)   # after 3 months of sales
    assert sold_share[11] == pytest.approx(0.9)  # after 12 months of sales


def test_construction_without_escalation_equals_cost():
    table = cash_flows(replace(BASE, construction_escalation=0))
    assert -table["construction"].sum() == pytest.approx(20_000 * 1.25 * 4_800)
    assert -cash_flows(BASE)["construction"].sum() > BASE.construction_cost


def test_land_cost_from_plot_ratio():
    # plot area = built-up area / plot ratio; land = plot area x price per m² of plot
    assert -cash_flows(BASE)["land"].sum() == pytest.approx(20_000 * 1.25 / 6.25 * 12_500)


@pytest.mark.skipif(not EXCEL.exists(), reason=f"{EXCEL.name} not found")
def test_matches_excel_at_base_case():
    model = read_excel_model(EXCEL)
    result, excel = summary(cash_flows(model["inputs"]), model["discount_rate"]), model["outputs"]
    assert result["irr_annual"] == pytest.approx(excel["irr_annual"], abs=1e-4)  # within 0.01 percentage points
    assert result["npv"] == pytest.approx(excel["npv"], rel=1e-3)
    assert result["peak_funding"] == pytest.approx(excel["peak_funding"], rel=1e-3)
    assert result["peak_funding_month"] == excel["peak_funding_month"]
    assert result["profit"] == pytest.approx(excel["profit"], rel=1e-3)
    assert result["total_cost"] == pytest.approx(excel["total_cost"], rel=1e-3)


def test_npv_at_the_irr_is_zero():
    # catches a wrong monthly/annual conversion of either the IRR or the discount rate
    table = cash_flows(BASE)
    irr = summary(table, 0.10)["irr_annual"]
    assert summary(table, irr)["npv"] == pytest.approx(0, abs=1)
