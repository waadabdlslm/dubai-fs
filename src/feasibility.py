"""Monthly cash flows for a Dubai flat development.

Python port of model/jvc_fs_model.xlsx. Includes land,
construction, soft costs, contingency, marketing, commission and sales receipts.
Finance and escrow rules are not included.

Areas are in m² (the Excel uses sq ft for some inputs; 1 m² = 10.7639 sq ft).
Sign convention: money out is negative, money in is positive, in AED.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import brentq

SQFT_PER_M2 = 10.7639
COST_COLUMNS = ["land", "construction", "soft_costs", "contingency", "marketing", "commission"]


@dataclass(frozen=True)
class Assumptions:
    sellable_area_m2: float         # total sellable area of the flats
    built_up_multiplier: float      # built-up area ÷ sellable area: corridors, lobbies, lifts, parking (1.3 in the Excel)
    land_price_per_m2_plot: float   # AED per m² of plot area
    plot_ratio: float               # built-up area ÷ plot area
    land_payment_month: int         # month the land is paid for
    construction_cost_per_m2: float # AED per m² of built-up area, in month-0 prices
    construction_escalation: float  # annual rise in construction prices (0.045 in the Excel), applied to each month's spend
    construction_start: int         # month construction starts
    construction_months: int        # length of construction; handover is the month after it ends
    sale_price_per_m2: float        # AED per m² of sellable area, the same for every sale for now
    sales_start: int                # launch month: the first units are sold
    sales_months: int               # months from launch until everything is sold
    deposit: float                  # share of the price paid at booking
    during_construction: float      # share paid in equal monthly instalments from the month after sale up to and including handover
    on_handover: float              # share paid at handover
    soft_cost_rate: float           # share of each month's construction spend (0.15 in the Excel)
    contingency_rate: float         # share of each month's construction spend (0.075 in the Excel)
    marketing_rate: float           # share of the value sold each month, booked in the month of sale (0.03 in the Excel)
    commission_rate: float          # share of the value sold each month, booked in the month of sale (0.02 in the Excel)
    # Cumulative share of units sold after a given number of months of sales, e.g.
    # ((3, 0.5), (12, 0.9)) for 50% in 3 months and 90% by month 12 (the Excel's case).
    # Straight lines between the points, reaching 100% at sales_months. Empty: sold evenly.
    sales_curve: tuple = ()

    @property
    def built_up_area_m2(self) -> float:
        return self.sellable_area_m2 * self.built_up_multiplier

    @property
    def plot_area_m2(self) -> float:
        return self.built_up_area_m2 / self.plot_ratio

    @property
    def land_cost(self) -> float:
        return self.plot_area_m2 * self.land_price_per_m2_plot

    @property
    def construction_cost(self) -> float:
        """Total hard cost in month-0 prices, before escalation."""
        return self.built_up_area_m2 * self.construction_cost_per_m2

    @property
    def gross_sales_value(self) -> float:
        return self.sellable_area_m2 * self.sale_price_per_m2


def cash_flows(a: Assumptions) -> pd.DataFrame:
    """Monthly cash-flow table: land, construction, sales receipts, net and cumulative."""
    if not np.isclose(a.deposit + a.during_construction + a.on_handover, 1.0):
        raise ValueError("deposit + during_construction + on_handover must add up to 1")
    if a.construction_months < 1 or a.sales_months < 1:
        raise ValueError("construction_months and sales_months must be at least 1")
    if min(a.construction_start, a.sales_start, a.land_payment_month) < 0:
        raise ValueError("construction_start, sales_start and land_payment_month cannot be negative")

    # cumulative share sold after k months of sales, k = 0 .. sales_months
    curve_months = [0] + [m for m, _ in a.sales_curve] + [a.sales_months]
    curve_shares = [0.0] + [s for _, s in a.sales_curve] + [1.0]
    if np.any(np.diff(curve_months) <= 0) or np.any(np.diff(curve_shares) < 0):
        raise ValueError("sales_curve months must rise and stay below sales_months, and shares must not fall")
    cumulative_sold = np.interp(np.arange(a.sales_months + 1), curve_months, curve_shares)

    handover = a.construction_start + a.construction_months
    last_sale = a.sales_start + a.sales_months - 1
    n = max(handover, last_sale, a.land_payment_month) + 1
    month = np.arange(n)

    land = np.zeros(n)
    land[a.land_payment_month] = -a.land_cost

    # S-curve: cumulative share spent after t of the build is (1 - cos(pi * t)) / 2,
    # so spending starts slowly, peaks mid-build and tails off before handover.
    # Each month's spend is then escalated from month-0 prices.
    construction = np.zeros(n)
    progress = np.arange(a.construction_months + 1) / a.construction_months
    construction[a.construction_start:handover] = -a.construction_cost * np.diff((1 - np.cos(np.pi * progress)) / 2)
    construction *= (1 + a.construction_escalation) ** (month / 12)

    receipts = np.zeros(n)
    sold = np.zeros(n)  # value of units sold each month (contract value, not cash)
    sold[a.sales_start:last_sale + 1] = a.gross_sales_value * np.diff(cumulative_sold)
    for s in range(a.sales_start, last_sale + 1):
        if s >= handover:  # sold after handover: paid in full at sale
            receipts[s] += sold[s]
            continue
        receipts[s] += sold[s] * a.deposit
        # instalments: months s+1 .. handover inclusive, i.e. handover - s of them
        receipts[s + 1:handover + 1] += sold[s] * a.during_construction / (handover - s)
        receipts[handover] += sold[s] * a.on_handover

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


def read_excel_model(path) -> dict:
    """Base-case inputs and results of the Excel model, looked up by their labels in column A.

    Returns {"inputs": Assumptions, "discount_rate", "hurdle_irr", "outputs": dict}.
    Values are as Excel last calculated them, so save the workbook in Excel after a change.
    """
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=True)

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
    return {"inputs": inputs, "discount_rate": x["Discount rate (annual)"],
            "hurdle_irr": x["Hurdle IRR (annual)"], "outputs": outputs}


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
