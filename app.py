"""Decision screen for the JVC flat development.

Run from the project root:  streamlit run app.py

The risk results (Monte Carlo, stress test, risk drivers, breakeven) are read from
results.json, written from notebooks/05_risk.ipynb. The "Test your own scenario"
section at the bottom recalculates one scenario live with src/feasibility.py and
compares it with the Excel base case, also calculated live; it does not rerun the
Monte Carlo.
"""
import json
import math
import sys
from dataclasses import replace
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
from scipy.optimize import brentq

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
import feasibility as fs  # noqa: E402

MODEL = ROOT / "model" / "jvc_fs_model.xlsx"
RESULTS = ROOT / "results.json"
SQFT = fs.SQFT_PER_M2

BLUE, ORANGE = "#257de0", "#f47230"  # categorical slots 1 and 2: low end, high end of each range
GRID, AXIS = "#e7e7e7", "#c2c2c2"


def pct(v, digits=1):
    return f"{v:.{digits}%}"


def aed_m(v):
    return f"{v / 1e6:,.1f}m AED"


def change(x, unit, digits=1):
    """Delta text for a metric, or None when it rounds to zero (no arrow when nothing changed)."""
    if x is None or math.isnan(x) or round(x, digits) == 0:
        return None
    return f"{x:+,.{digits}f}{unit}"


@st.cache_data
def load_results(modified):  # the file's modification time is part of the cache key, so a rewritten file is read again
    return json.loads(RESULTS.read_text(encoding="utf-8"))


@st.cache_data
def load_model(modified):
    return fs.read_excel_model(MODEL)


@st.cache_data
def run(a, rate):
    table = fs.cash_flows(a)
    return table, fs.summary(table, rate)


def irr_or_floor(a):
    """Annual IRR, or -100% when there is none (the flows never turn positive)."""
    irr = fs.summary(fs.cash_flows(a), 0.0)["irr_annual"]
    return -1.0 if pd.isna(irr) else irr


def solve(f, lo, hi):
    """Root of f in [lo, hi], or NaN when f does not change sign there."""
    f_lo, f_hi = f(lo), f(hi)
    if f_lo * f_hi > 0:
        return float("nan")
    return brentq(f, lo, hi, xtol=1e-6)


@st.cache_data
def thresholds(a, hurdle):
    """Sale price (AED/sq ft) that gives exactly the hurdle IRR, and the most the land can cost (AED/m² of plot) for it."""
    price = solve(lambda p: irr_or_floor(replace(a, sale_price_per_m2=p)) - hurdle, 0.2 * a.sale_price_per_m2, 5 * a.sale_price_per_m2)
    # the search starts just above zero: with free land nothing is spent in month 0 and there is no IRR
    land = solve(lambda l: irr_or_floor(replace(a, land_price_per_m2_plot=l)) - hurdle, 1.0, max(5 * a.land_price_per_m2_plot, 50_000))
    return price / SQFT, land


st.set_page_config(page_title="JVC flat development: decision", layout="wide")
res, model = load_results(RESULTS.stat().st_mtime), load_model(MODEL.stat().st_mtime)
if "sales_paces" not in res:
    st.error("results.json is from an older run and has no sales paces. Rebuild it from `05_risk`.")
    st.stop()
BASE, RATE, HURDLE = model["inputs"], model["discount_rate"], model["hurdle_irr"]
mc, bc = res["monte_carlo"], res["base_case"]
RISK_HURDLE = res["hurdle_irr"]  # the hurdle the risk results were calculated at
base_table, base_live = run(BASE, RATE)
base_price_be, base_land_be = thresholds(BASE, HURDLE)

# ---------------------------------------------------------------- verdict
st.title(f"JVC apartment project: does it clear the {pct(RISK_HURDLE, 0)} hurdle?")
st.caption(f"{res['project']} · risk results from the run on {res['generated']} · money in AED")

stale = [name for name, now, then in [
    ("base-case IRR", round(base_live["irr_annual"], 4), bc["irr"]),
    ("hurdle", HURDLE, res["hurdle_irr"]),
    ("discount rate", RATE, res["discount_rate"]),
] if now != then]
if stale:
    st.warning(f"The Excel model no longer matches results.json ({', '.join(stale)} changed). "
               "The risk results below are from the old model: rerun `05_risk` and rebuild results.json.")

below = bc["irr"] < RISK_HURDLE
be = res["breakeven_price_per_sqft"]
normal, weak = mc["by_market"]["normal"], mc["by_market"]["weak"]
st.markdown(
    f"### {'✖ Below the hurdle' if below else '✔ Clears the hurdle'}: base-case IRR {pct(bc['irr'])} against {pct(RISK_HURDLE, 0)}"
)
st.markdown(
    f"The base case is {abs(bc['irr'] - RISK_HURDLE) * 100:.1f} pts {'below' if below else 'above'} the hurdle. "
    f"A sale price of **{be['base_sales_pace']:,.0f} AED/sq ft** ({be['base_sales_pace'] / bc['sale_price_per_sqft'] - 1:+.1%} on "
    f"{bc['sale_price_per_sqft']:,.0f}) would give exactly {pct(RISK_HURDLE, 0)}. "
    f"In a weak market the NPV is negative in **{pct(weak['p_npv_negative'], 0)}** of scenarios; "
    f"in a normal market the project misses the hurdle **{pct(normal['p_irr_below_hurdle'], 0)}** of the time."
)

c1, c2, c3, c4 = st.columns(4)
c1.metric(f"Chance IRR < {pct(RISK_HURDLE, 0)}", pct(mc["p_irr_below_hurdle"]))
c2.metric("Chance NPV < 0", pct(mc["p_npv_negative"]))
c3.metric("Median IRR", pct(mc["irr_p50"]))
c3.caption(f"P10 {pct(mc['irr_p10'])} · P90 {pct(mc['irr_p90'])}")
c4.metric("Peak funding, P90", aed_m(mc["peak_funding_p90"]))
c4.caption(f"base case {aed_m(bc['peak_funding'])}")

m1, m2 = st.columns(2)
for col, r, label in [(m1, normal, "Normal market"), (m2, weak, "Weak market")]:
    col.markdown(
        f"**{label}** ({r['scenarios']:,} of {mc['scenarios']:,} scenarios): misses the hurdle **{pct(r['p_irr_below_hurdle'])}** of the time, "
        f"NPV negative **{pct(r['p_npv_negative'])}**, median IRR **{pct(r['irr_p50'])}**"
    )

st.divider()

# ---------------------------------------------------------------- top 3 risk drivers
left, right = st.columns([3, 2])
with left:
    st.subheader("Top 3 risk drivers")
    st.caption(f"IRR when each input moves across a realistic range on its own; base case {pct(bc['irr'])}, dashed line = {pct(RISK_HURDLE, 0)} hurdle.")
    drivers = pd.DataFrame(res["risk_drivers"][:3])
    bars = pd.concat([
        drivers.assign(end="Low end of range", irr=drivers["irr_low"], label=drivers["low_label"]),
        drivers.assign(end="High end of range", irr=drivers["irr_high"], label=drivers["high_label"]),
    ])
    bars["base"] = bc["irr"]
    order = list(drivers["input"])
    span = (min(bars["irr"].min(), RISK_HURDLE) - 0.07, max(bars["irr"].max(), RISK_HURDLE) + 0.07)  # room for the value labels
    y = alt.Y("input:N", sort=order, title=None, axis=alt.Axis(labelLimit=260))
    colour = alt.Color("end:N", scale=alt.Scale(domain=["Low end of range", "High end of range"], range=[BLUE, ORANGE]),
                       legend=alt.Legend(orient="bottom", title=None))
    tooltip = [alt.Tooltip("input:N", title="Input"), alt.Tooltip("end:N", title="End"), alt.Tooltip("label:N", title="Value"),
               alt.Tooltip("irr:Q", title="IRR", format=".1%")]
    base_chart = alt.Chart(bars)
    chart = (
        base_chart.mark_bar(height=18, cornerRadius=4).encode(
            y=y, x=alt.X("base:Q", title="IRR", scale=alt.Scale(domain=span, nice=False), axis=alt.Axis(format="%", gridColor=GRID, domainColor=AXIS)), x2="irr:Q",
            color=colour, yOffset=alt.YOffset("end:N", sort=["Low end of range", "High end of range"]), tooltip=tooltip)
        + base_chart.transform_filter("datum.irr >= datum.base").mark_text(align="left", dx=4, fontSize=11, color="#666666").encode(
            y=y, yOffset=alt.YOffset("end:N", sort=["Low end of range", "High end of range"]), x="irr:Q", text="label:N")
        + base_chart.transform_filter("datum.irr < datum.base").mark_text(align="right", dx=-4, fontSize=11, color="#666666").encode(
            y=y, yOffset=alt.YOffset("end:N", sort=["Low end of range", "High end of range"]), x="irr:Q", text="label:N")
        + alt.Chart(pd.DataFrame({"x": [RISK_HURDLE]})).mark_rule(strokeDash=[4, 4], color="#191919").encode(x="x:Q")
        + alt.Chart(pd.DataFrame({"x": [bc["irr"]]})).mark_rule(color=AXIS).encode(x="x:Q")
    ).properties(height=260)
    st.altair_chart(chart, width="stretch")
    with st.expander("All risk drivers"):
        st.dataframe(
            pd.DataFrame(res["risk_drivers"])[["input", "low_label", "high_label", "irr_low", "irr_high", "swing"]]
            .rename(columns={"input": "Input", "low_label": "Low", "high_label": "High", "irr_low": "IRR at low",
                             "irr_high": "IRR at high", "swing": "Swing"})
            .style.format({"IRR at low": "{:.1%}", "IRR at high": "{:.1%}", "Swing": "{:.1%}"}),
            hide_index=True, width="stretch",
        )

with right:
    st.subheader("What the project can bear")
    rlv = res["residual_land_value"]
    st.metric(f"Breakeven sale price for {pct(RISK_HURDLE, 0)}", f"{be['base_sales_pace']:,.0f} AED/sq ft")
    st.caption(f"against {bc['sale_price_per_sqft']:,.0f} assumed; {be['weak_market_sales_pace']:,.0f} at a weak-market sales pace")
    st.metric(f"Most the land can cost for {pct(RISK_HURDLE, 0)}", aed_m(rlv["base_sales_pace"]))
    st.caption(f"against {aed_m(rlv['excel_land_cost'])} assumed; {aed_m(rlv['weak_market_sales_pace'])} at a weak-market sales pace")

    stt = res["stress_test"]
    st.subheader(f"Stress test: {stt['name']}")
    st.caption(f"Price {stt['price_change']:+.1%} (the worst 8-quarter fall, {stt['price_fall_period']}) to {stt['sale_price_per_sqft']:,.0f} AED/sq ft, "
               f"with weak-market sales over {stt['sales_months']} months.")
    s1, s2, s3 = st.columns(3)
    s1.metric("IRR", pct(stt["irr"]))
    s2.metric("Profit, AED", f"{stt['profit'] / 1e6:,.1f}m")
    s3.metric("Peak funding, AED", f"{stt['peak_funding'] / 1e6:,.1f}m")

with st.expander("Does the answer depend on the assumptions?"):
    st.markdown("Same 10,000 scenarios at three weak-market probabilities and two ways of treating cost overruns.")
    sens = pd.DataFrame(res["sensitivity"])
    sens["overrun"] = sens["overrun"].map({"replaces_contingency": "replaces contingency, -2.5% to +17.5%",
                                           "on_top_of_contingency": "on top of contingency, 0% to +20%"})
    st.dataframe(
        sens[["weak_probability", "overrun", "p_irr_below_hurdle", "p_npv_negative", "irr_p50"]]
        .rename(columns={"weak_probability": "Weak-market probability", "overrun": "Cost overrun",
                         "p_irr_below_hurdle": f"Chance IRR < {pct(RISK_HURDLE, 0)}", "p_npv_negative": "Chance NPV < 0", "irr_p50": "IRR P50"})
        .style.format({"Weak-market probability": "{:.0%}", f"Chance IRR < {pct(RISK_HURDLE, 0)}": "{:.1%}", "Chance NPV < 0": "{:.1%}", "IRR P50": "{:.1%}"}),
        hide_index=True, width="stretch",
    )

st.divider()

# ---------------------------------------------------------------- test your own scenario
def as_pct(x):
    return round(x * 100, 4)  # 0.075 -> 7.5; dividing by 100 gives back the same float


def pace_label(months, curve):
    return f"{months} months, {as_pct(curve[0][1]):g}% / {as_pct(curve[1][1]):g}%"


PACES = {f"Excel base case ({pace_label(BASE.sales_months, BASE.sales_curve)})": (BASE.sales_months, BASE.sales_curve)}
for p in res["sales_paces"].values():
    PACES[f"{p['label']} ({pace_label(p['sales_months'], p['sales_curve'])})"] = (p["sales_months"], tuple(map(tuple, p["sales_curve"])))
CUSTOM = "Custom"
EXCEL_PACE = next(iter(PACES))

DEFAULTS = {
    "price": round(BASE.sale_price_per_m2 / SQFT),
    "cost": round(BASE.construction_cost_per_m2 / SQFT),
    "land": float(BASE.land_price_per_m2_plot),  # float whether Excel gives 7266 or 7266.0
    "plot_ratio": float(BASE.plot_ratio),
    "soft": as_pct(BASE.soft_cost_rate),
    "contingency": as_pct(BASE.contingency_rate),
    "escalation": as_pct(BASE.construction_escalation),
    "months": BASE.construction_months,
    "pace": EXCEL_PACE,
    "sales_months": BASE.sales_months,
    "share_3": as_pct(BASE.sales_curve[0][1]),
    "share_12": as_pct(BASE.sales_curve[1][1]),
    "deposit": as_pct(BASE.deposit),
    "during": as_pct(BASE.during_construction),
    "handover": as_pct(BASE.on_handover),
    "rate": as_pct(RATE),
    "hurdle": as_pct(HURDLE),
}
for k, v in DEFAULTS.items():
    st.session_state.setdefault(k, v)


def reset():
    st.session_state.update(DEFAULTS)


def apply_pace():
    if st.session_state.pace in PACES:
        months, curve = PACES[st.session_state.pace]
        st.session_state.update(sales_months=months, share_3=as_pct(curve[0][1]), share_12=as_pct(curve[1][1]))


def pace_edited():
    now = (st.session_state.sales_months, ((3, st.session_state.share_3 / 100), (12, st.session_state.share_12 / 100)))
    st.session_state.pace = next((name for name, pace in PACES.items() if pace == now), CUSTOM)


head, button = st.columns([5, 1], vertical_alignment="bottom")
head.subheader("Test your own scenario")
button.button("Reset to base case", on_click=reset, width="stretch")
st.caption("Recalculates one scenario with `src/feasibility.py` (the Python port of the Excel model). "
           "The inputs start at the Excel base case, and results are compared with it. "
           "This does not rerun the 10,000-scenario risk results above.")

g1, g2, g3, g4 = st.columns(4, gap="large")
with g1.container(border=True):
    st.markdown("**Prices and land**")
    st.slider("Sale price (AED/sq ft)", 1_000, 2_500, key="price", step=10)
    st.number_input("Land price (AED/m² of plot)", 0.0, 50_000.0, key="land", step=50.0, format="%.0f")  # steps from the typed value, no snapping
    st.number_input("Plot ratio (built-up area ÷ plot)", 1.0, 10.0, key="plot_ratio", step=0.1, format="%.1f")
with g2.container(border=True):
    st.markdown("**Construction**")
    st.slider("Construction cost (AED/sq ft of built-up area)", 400, 900, key="cost", step=5)
    st.slider("Cost escalation (% a year)", 0.0, 10.0, key="escalation", step=0.5, format="%.1f")
    st.slider("Construction duration (months)", 18, 48, key="months", step=1)
    st.slider("Soft costs (% of hard cost)", 0.0, 30.0, key="soft", step=0.5, format="%.1f")
    st.slider("Contingency (% of hard cost)", 0.0, 20.0, key="contingency", step=0.5, format="%.1f")
with g3.container(border=True):
    st.markdown("**Sales pace**")
    st.selectbox("Start from", [*PACES, CUSTOM], key="pace", on_change=apply_pace)
    st.number_input("Sales period (months from launch)", 1, 60, key="sales_months", step=1, on_change=pace_edited)
    st.slider("Share sold in the first 3 months (%)", 0.0, 100.0, key="share_3", step=1.0, format="%.0f", on_change=pace_edited)
    st.slider("Share sold by month 12 (%)", 0.0, 100.0, key="share_12", step=1.0, format="%.0f", on_change=pace_edited)
with g4.container(border=True):
    st.markdown("**Payment plan and returns**")
    st.number_input("Paid at booking (%)", 0.0, 100.0, key="deposit", step=5.0, format="%.1f")
    st.number_input("Paid during construction (%)", 0.0, 100.0, key="during", step=5.0, format="%.1f")
    st.number_input("Paid at handover (%)", 0.0, 100.0, key="handover", step=5.0, format="%.1f")
    st.number_input("Discount rate (% a year)", 0.0, 50.0, key="rate", step=0.5, format="%.1f")
    st.number_input("Hurdle IRR (% a year)", 0.0, 50.0, key="hurdle", step=0.5, format="%.1f")

s = st.session_state
errors = []
paid = s.deposit + s.during + s.handover
if abs(paid - 100) > 1e-9:
    errors.append(f"The payment plan adds up to {paid:g}%. Booking, construction and handover must add up to 100%.")
if s.sales_months <= 12:
    errors.append(f"The sales period is {s.sales_months} months. It must be longer than 12 months, because the sales curve has a point at month 12.")
if s.share_3 > s.share_12:
    errors.append(f"{s.share_3:g}% sold in the first 3 months is more than the {s.share_12:g}% sold by month 12. The share sold can't fall.")
if errors:
    for e in errors:
        st.error(e)
    st.stop()

rate, hurdle = s.rate / 100, s.hurdle / 100
live_inputs = replace(
    BASE,
    sale_price_per_m2=s.price * SQFT,
    construction_cost_per_m2=s.cost * SQFT,
    land_price_per_m2_plot=s.land,
    plot_ratio=s.plot_ratio,
    construction_escalation=s.escalation / 100,
    construction_months=s.months,
    soft_cost_rate=s.soft / 100,
    contingency_rate=s.contingency / 100,
    sales_months=s.sales_months,
    sales_curve=((3, s.share_3 / 100), (12, s.share_12 / 100)),
    deposit=s.deposit / 100,
    during_construction=s.during / 100,
    on_handover=s.handover / 100,
)
table, live = run(live_inputs, rate)
price_be, land_be = thresholds(live_inputs, hurdle)
is_base = live_inputs == BASE and rate == RATE and hurdle == HURDLE

st.markdown("**Result**" + (" · these are the Excel base-case inputs" if is_base else " · changes are against the Excel base case"))
irr = live["irr_annual"]
hurdle_txt = pct(hurdle, 1 if s.hurdle % 1 else 0)
l1, l2, l3, l4, l5 = st.columns(5)
l1.metric("IRR", pct(irr) if pd.notna(irr) else "n/a",
          change((irr - base_live["irr_annual"]) * 100, " pts") if pd.notna(irr) else None)
l2.metric(f"Clears {hurdle_txt}?", "Yes" if pd.notna(irr) and irr >= hurdle else "No")
l3.metric(f"NPV at {pct(rate)}", aed_m(live["npv"]), change((live["npv"] - base_live["npv"]) / 1e6, "m"))
l3.caption(f"compared with the base case at {pct(RATE)}")
l4.metric("Margin on cost", pct(live["margin_on_cost"]), change((live["margin_on_cost"] - base_live["margin_on_cost"]) * 100, " pts"))
l5.metric("Peak funding", aed_m(live["peak_funding"]), change((live["peak_funding"] - base_live["peak_funding"]) / 1e6, "m"), delta_color="inverse")

k1, k2, _ = st.columns([2, 2, 1])
k1.metric(f"Sale price needed for {hurdle_txt}", f"{price_be:,.0f} AED/sq ft" if pd.notna(price_be) else "n/a",
          change(price_be - base_price_be, " AED/sq ft", 0), delta_color="inverse")
k1.caption(f"against {s.price:,} in this scenario: {price_be / s.price - 1:+.1%}" if pd.notna(price_be)
           else "no sale price in the search range reaches the hurdle")
land_total = land_be * live_inputs.plot_area_m2
k2.metric(f"Most the land can cost for {hurdle_txt}", aed_m(land_total) if pd.notna(land_be) else "n/a",
          change((land_total - base_land_be * BASE.plot_area_m2) / 1e6, "m") if pd.notna(land_be) else None)
k2.caption(f"{land_be:,.0f} AED/m² of plot, against {s.land:,.0f} in this scenario" if pd.notna(land_be)
           else "the hurdle is out of reach even with free land")

cum = table["cumulative"].reset_index().assign(cumulative_m=lambda d: d["cumulative"] / 1e6)
line = (
    alt.Chart(cum).mark_line(strokeWidth=2, color=BLUE).encode(
        x=alt.X("month:Q", title="Month", axis=alt.Axis(gridColor=GRID, domainColor=AXIS)),
        y=alt.Y("cumulative_m:Q", title="Cumulative cash flow (AED m)", axis=alt.Axis(gridColor=GRID, domainColor=AXIS)),
        tooltip=[alt.Tooltip("month:Q", title="Month"), alt.Tooltip("cumulative_m:Q", title="Cumulative (AED m)", format=",.1f")])
    + alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color=AXIS).encode(y="y:Q")
).properties(height=260)
st.altair_chart(line, width="stretch")
st.caption(f"Peak funding is the lowest point of this line: {aed_m(live['peak_funding'])} in month {live['peak_funding_month']}. "
           "No finance cost, escrow or tax is modelled.")
