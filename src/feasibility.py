"""Monthly cash flows for a Dubai flat development.

Includes land, construction, soft costs, contingency, marketing, commission and
sales receipts. Finance and escrow rules are not included.

Sign convention: money out is negative, money in is positive, in AED.
Month 0 is the land purchase.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import brentq

COST_COLUMNS = ["land", "construction", "soft_costs", "contingency", "marketing", "commission"]


@dataclass(frozen=True)
class Assumptions:
    land_cost: float            # AED, paid in month 0
    construction_cost: float    # AED, total hard cost, spent over construction on an S-curve
    construction_start: int     # month construction starts
    construction_months: int    # length of construction; handover is the month after it ends
    sellable_area_m2: float     # total sellable area of the flats
    sale_price_per_m2: float    # AED/m², the same for every sale for now
    sales_start: int            # month the first units are sold
    sales_months: int           # sales are spread evenly over this many months
    deposit: float              # share of the price paid at sale
    during_construction: float  # share paid in equal monthly instalments from the month after sale up to and including handover
    on_handover: float          # share paid at handover
    soft_cost_rate: float       # share of each month's construction spend (0.10 in the Excel)
    contingency_rate: float     # share of each month's construction spend (0.05 in the Excel)
    marketing_rate: float       # share of the value sold each month, booked in the month of sale (0.03 in the Excel)
    commission_rate: float      # share of the value sold each month, booked in the month of sale (0.02 in the Excel)


def cash_flows(a: Assumptions) -> pd.DataFrame:
    """Monthly cash-flow table: land, construction, sales receipts, net and cumulative."""
    if not np.isclose(a.deposit + a.during_construction + a.on_handover, 1.0):
        raise ValueError("deposit + during_construction + on_handover must add up to 1")
    if a.construction_months < 1 or a.sales_months < 1:
        raise ValueError("construction_months and sales_months must be at least 1")
    if a.construction_start < 0 or a.sales_start < 0:
        raise ValueError("construction_start and sales_start cannot be negative")

    handover = a.construction_start + a.construction_months
    last_sale = a.sales_start + a.sales_months - 1
    n = max(handover, last_sale) + 1

    land = np.zeros(n)
    land[0] = -a.land_cost

    # S-curve: cumulative share spent after t of the build is (1 - cos(pi * t)) / 2,
    # so spending starts slowly, peaks mid-build and tails off before handover
    construction = np.zeros(n)
    progress = np.arange(a.construction_months + 1) / a.construction_months
    construction[a.construction_start:handover] = -a.construction_cost * np.diff((1 - np.cos(np.pi * progress)) / 2)

    receipts = np.zeros(n)
    sold = np.zeros(n)  # value of units sold each month (contract value, not cash)
    sold_per_month = a.sellable_area_m2 * a.sale_price_per_m2 / a.sales_months
    sold[a.sales_start:last_sale + 1] = sold_per_month
    for s in range(a.sales_start, last_sale + 1):
        if s >= handover:  # sold after handover: paid in full at sale
            receipts[s] += sold_per_month
            continue
        receipts[s] += sold_per_month * a.deposit
        # instalments: months s+1 .. handover inclusive, i.e. handover - s of them
        receipts[s + 1:handover + 1] += sold_per_month * a.during_construction / (handover - s)
        receipts[handover] += sold_per_month * a.on_handover

    table = pd.DataFrame(
        {
            "land": land,
            "construction": construction,
            "soft_costs": construction * a.soft_cost_rate,
            "contingency": construction * a.contingency_rate,
            "marketing": -sold * a.marketing_rate,
            "commission": -sold * a.commission_rate,
            "sales_receipts": receipts,
        },
        index=pd.RangeIndex(n, name="month"),
    )
    table["net"] = table.sum(axis=1)
    table["cumulative"] = table["net"].cumsum()
    return table


def summary(table: pd.DataFrame, annual_discount_rate: float) -> dict:
    """Profit, margin on cost, IRR, NPV and peak funding from a cash_flows() table.

    IRR is solved on the monthly cash flows, so it is a monthly rate, annualised as
    (1 + r)^12 - 1. The annual discount rate is converted to a monthly one,
    (1 + d)^(1/12) - 1, before discounting month t by (1 + monthly)^t.
    """
    net = table["net"].to_numpy()
    months = np.arange(len(net))

    def npv_monthly(rate):
        return float(np.sum(net / (1 + rate) ** months))

    total_cost = -table[COST_COLUMNS].to_numpy().sum()
    profit = net.sum()
    try:
        irr_monthly = brentq(npv_monthly, -0.99, 10.0)
    except ValueError:  # no sign change: IRR not defined
        irr_monthly = np.nan
    monthly_discount = (1 + annual_discount_rate) ** (1 / 12) - 1

    return {
        "revenue": float(table["sales_receipts"].sum()),
        "total_cost": float(total_cost),
        "profit": float(profit),
        "margin_on_cost": float(profit / total_cost),
        "irr_annual": float((1 + irr_monthly) ** 12 - 1),
        "npv": npv_monthly(monthly_discount),
        "peak_funding": float(max(0.0, -table["cumulative"].min())),
        "peak_funding_month": int(table["cumulative"].idxmin()),
    }
