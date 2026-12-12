import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from feasibility import Assumptions, cash_flows, summary  # noqa: E402

BASE = Assumptions(
    land_cost=50e6, construction_cost=120e6, construction_start=6, construction_months=30,
    sellable_area_m2=20_000, sale_price_per_m2=12_000, sales_start=3, sales_months=40,
    deposit=0.10, during_construction=0.50, on_handover=0.40,
    soft_cost_rate=0.10, contingency_rate=0.05, marketing_rate=0.03, commission_rate=0.02,
)  # handover in month 36


@pytest.mark.parametrize("sales_start, sales_months", [
    (3, 40),   # off-plan sales running past handover
    (0, 1),    # everything sold in month 0, before construction starts
    (35, 1),   # sold in the last month before handover: one instalment, at handover
    (30, 12),  # sales spanning handover
    (40, 5),   # all sold after handover: paid in full at sale
])
def test_sales_receipts_equal_sellable_area_times_price(sales_start, sales_months):
    a = replace(BASE, sales_start=sales_start, sales_months=sales_months)
    assert cash_flows(a)["sales_receipts"].sum() == pytest.approx(a.sellable_area_m2 * a.sale_price_per_m2)



# Parity with the Excel feasibility model at base case. Fill in the Excel's inputs and
# its three outputs; until then the test is skipped rather than passing on made-up numbers.
EXCEL_INPUTS = None  # Assumptions(...) with the Excel's base-case inputs
EXCEL_DISCOUNT_RATE = None  # annual, e.g. 0.10
EXCEL_OUTPUTS = None  # {"irr_annual": ..., "npv": ..., "peak_funding": ...}


@pytest.mark.skipif(EXCEL_OUTPUTS is None, reason="Excel base-case inputs and outputs not filled in yet")
def test_matches_excel_at_base_case():
    result = summary(cash_flows(EXCEL_INPUTS), EXCEL_DISCOUNT_RATE)
    assert result["irr_annual"] == pytest.approx(EXCEL_OUTPUTS["irr_annual"], abs=1e-4)  # within 0.01 percentage points
    assert result["npv"] == pytest.approx(EXCEL_OUTPUTS["npv"], rel=1e-3)
    assert result["peak_funding"] == pytest.approx(EXCEL_OUTPUTS["peak_funding"], rel=1e-3)


def test_npv_at_the_irr_is_zero():
    # catches a wrong monthly/annual conversion of either the IRR or the discount rate
    table = cash_flows(BASE)
    irr = summary(table, 0.10)["irr_annual"]
    assert summary(table, irr)["npv"] == pytest.approx(0, abs=1)
