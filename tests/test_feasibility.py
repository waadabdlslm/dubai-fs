import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from feasibility import SQFT_PER_M2, Assumptions, cash_flows, summary  # noqa: E402

EXCEL = ROOT / "model" / "dubai-fs (assumptions & cashflow).xlsx"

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


def read_excel_base_case(path):
    """Inputs and results of the Excel model, looked up by their labels in column A."""
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=True)  # values as last calculated by Excel

    def by_label(sheet):
        return {str(r[0].value).strip(): r[1].value for r in wb[sheet].iter_rows(max_col=2) if r[0].value}

    x, out = by_label("Assumptions"), by_label("Cash Flow")
    inputs = Assumptions(
        sellable_area_m2=x["Sellable area (m²) (sq ft)"],  # column B holds the m² figure
        built_up_multiplier=x["Built-up area (multiplier)"],
        land_price_per_m2_plot=x["Land price (AED per m² of plot)"],
        plot_ratio=x["Plot ratio (built-up area ÷ plot area)"],
        land_payment_month=x["Land payment month"],
        construction_cost_per_m2=x["Construction cost per sq ft of built-up area (AED)"] * SQFT_PER_M2,
        construction_escalation=x["Construction cost escalation (annual)"],
        construction_start=x["Construction start month"],
        construction_months=x["Construction duration (months)"],
        sale_price_per_m2=x["Sales price per sq ft (AED)"] * SQFT_PER_M2,
        sales_start=x["Launch month"],
        sales_months=x["Sales period (months)"],
        deposit=x["Payment plan: at booking"],
        during_construction=x["Payment plan: during construction"],
        on_handover=x["Payment plan: at handover"],
        soft_cost_rate=x["Soft costs (% of hard costs)"],
        contingency_rate=x["Contingency (% of hard costs)"],
        marketing_rate=x["Marketing (% of sales)"],
        commission_rate=x["Agent commission (% of sales)"],
        sales_curve=((3, x["Share of sales in the first 3 months"]), (12, x["Share of sales by month 12"])),
    )
    outputs = {
        "irr_annual": out["IRR (annual)"],
        "npv": out["NPV at discount rate (AED)"],
        "peak_funding": out["Peak funding (AED)"],
        "peak_funding_month": out["Peak funding month"],
        "profit": out["Profit (AED)"],
        "total_cost": out["Total cost (AED)"],
    }
    return inputs, x["Discount rate (annual)"], outputs


@pytest.mark.skipif(not EXCEL.exists(), reason=f"{EXCEL.name} not found")
def test_matches_excel_at_base_case():
    inputs, discount_rate, excel = read_excel_base_case(EXCEL)
    result = summary(cash_flows(inputs), discount_rate)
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
