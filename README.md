# Dubai development feasibility under price risk

**Should a developer build a mid-rise apartment building in JVC right now?**

I wanted to understand what actually decides whether a development project gets a yes or a no from a financial point of view. The developer sets a hurdle, the minimum return they'd want for taking on the risk, and the project either clears it or it doesn't. If it doesn't, something is off: the land cost too much, the sale price is too low, or the money comes in too slowly to cover the cost of building.

I also wanted to use real history instead of guesses: what land, flats and construction have actually cost in Dubai, so the numbers behind the decision come from data.

![The app's decision screen: the verdict, the chance of missing the 20% hurdle, the top risk drivers and what the project can bear](figures/app.png)

## The answer

At today's JVC prices (1,600 AED/sq ft) and a standard 20/40/40 payment plan, the project's IRR is **16.6%**, below a **20%** hurdle. Across 10,000 simulated scenarios it misses the hurdle **about two times in three** (66%).

It's close, though. It only needs **+2.6% on price (1,642 AED/sq ft)** to reach 20%. What really decides it is the market:

- **Weak market:** it earns less than the 12.5% discount rate (NPV negative) 91% of the time, with a median IRR of 4%.
- **Normal market:** it misses the hurdle 40% of the time.
- **If 2017–2019 happened again** (prices down 16%, slow sales), the IRR goes negative (−3.1%) and the project loses AED 7.5M.

![IRR distribution across 10,000 scenarios: two in three miss the 20% hurdle, weak markets almost always](figures/irr_distribution.png)

|                                | Result                                    |
| ------------------------------ | ----------------------------------------- |
| Base-case IRR / NPV at 12.5%   | 16.6% / +AED 6.0M                         |
| Profit / margin on cost        | AED 31.5M / 14.0%                         |
| Peak funding (base / P90)      | AED 85.1M / 123.0M                        |
| Chance IRR < 20%               | 66%                                       |
| Chance NPV < 0                 | 48%                                       |
| IRR P10 / P50 / P90            | −0.1% / 13.1% / 34.0%                     |
| Sale price needed for 20%      | 1,642 AED/sq ft (1,723 if sales are slow) |
| Most the land can cost for 20% | AED 42.6M (I assumed 46.8M)               |

So if a developer asked me "should I build this?", I'd say it depends, and the analysis shows on what. You have to look at the big picture, meaning where the market is heading, as well as your own costs: construction, soft costs, how long you build for, how much contingency you keep, how fast you launch off-plan sales and how fast you sell out. And if you're still holding units after handover, you've built something without getting paid for it yet.

## What surprised me

How many things feed into whether a project is feasible. I expected it to come down to sale price, land price and construction cost, and those are the biggest three. But how long it takes to sell, how long it takes to build, the payment plan and the plot ratio all move the answer too.

![Tornado chart: sale price, land and construction cost move the IRR most; soft costs, construction time, escalation, sales pace and contingency much less](figures/tornado.png)

Timing was the biggest surprise. Selling faster at launch, the way JVC projects actually sold in 2021–2023, raised the IRR from 14.0% to 16.6% without changing the profit at all. My first payment plan took 40% at booking and gave a much higher IRR (around 20%), but no real JVC plan asks for that much up front. With real plans, which take 5–20% at booking, it falls to 11–14%.

## Why JVC

In my first look at the data, Al Barsha South Fourth (DLD's name for JVC) was one of the busiest areas in Dubai for flat sales, and the median price was cheaper than most of the other busy areas. It's also mostly mid-rise buildings, which fits the project I wanted to model. I tried Business Bay as well, but that's towers.

## How I got there

**1. Data.** Dubai Land Department's full transaction history from Dubai Pulse: two CSVs (about 1 GB), 2010 to December 2026. Some dates were in the Hijri calendar, and DLD's own price-per-m² column had impossible values, so I recalculated it myself.

**2. Cleaning** (`02_clean_sales`, `src/clean.py`). Flat market sales only, which leaves 841,407 sales. "Sales" in DLD also includes developer registrations and lease-to-own deals that sell far below market, so I kept a fixed list of the real sale types. I removed outliers within each area and year, so that genuine price growth over time doesn't get cut off as an outlier.

**3. Price index** (`03_price_index`). I couldn't just use the median sale price, because what gets sold keeps changing. Off-plan flats sell for about 35% more than ready ones, and their share of sales went from about 1 in 10 in 2011 to over half by 2016 (three quarters now), so the median goes up even when prices don't. In 2019 the median said 132.0 when my index said 103.0. The index compares like with like: it measures price changes with area, size, bedrooms and off-plan vs ready all held the same. Mine grows about the same as DLD's official index (+73.5% vs +74.6% over 2011–2024) and turns about two quarters earlier.

![Price index: the raw median swings with the mix of what gets sold (132 vs 103 in 2019Q4), while my index grows like DLD's official one](figures/price_index.png)

**4. Forecast** (`04_forecast`). I tested four simple ways of forecasting the index two years ahead, on past data only, starting from 2016 so the test includes the 2015–2020 fall. AR(2), which forecasts from the last two quarters' changes, had the smallest errors overall (9.0% vs 10.1% for "prices stay the same"). It wasn't a clear win, though: "prices stay the same" did better during the fall, and a momentum model did slightly better during the boom. None of them saw the turning points coming. What I used in the end were the forecast's **mistakes**: how far off it has been in the past is how much price risk goes into the simulation.

**5. Feasibility model** (`model/jvc_fs_model.xlsx`, `src/feasibility.py`). A monthly cash-flow model in Excel, rebuilt in Python and tested against it. They agree to under a millionth of a dirham.

| Input                    | Value                                          | Where it comes from                                       |
| ------------------------ | ---------------------------------------------- | --------------------------------------------------------- |
| Size                     | 14,865 m² sellable (~210 units), built-up 1.3× | Typical JVC unit mix                                      |
| Land                     | 7,266 AED/m² of plot, plot ratio 3 → AED 46.8M | DLD land sales in JVC, 2023–2026; plot ratio assumed      |
| Construction             | 600 AED/sq ft, 30 months, +4.5% a year         | AESG mid-rise range; Dubai construction cost index        |
| Soft costs / contingency | 15% / 7.5% of construction                     | Dubai advisors quote 15–25% soft costs; 5–10% contingency |
| Sale price               | 1,600 AED/sq ft                                | JVC off-plan median, last 12 months: ~1,582               |
| Sales pace               | 50% in 3 months, 90% by 12, all in 20          | My analysis of JVC launches                               |
| Payment plan             | 20% / 40% / 40%                                | Standard staged plan on JVC listings                      |
| Discount rate / hurdle   | 12.5% / 20%                                    | Developer cost of equity, plus a premium for risk         |

**6. Risk** (`05_risk`). 10,000 scenarios. In each one the market is either normal or weak, and when it's weak, prices fall, sales slow down and delays are more likely, all together, the way they did in 2017–2019. Cost overruns are drawn separately. I checked whether the answer depends on how often weak markets happen (20%, 30% or 44%), and it barely moves. My first version counted cost overruns on top of the contingency, which counted the same risk twice and raised the chance of missing the hurdle by 16–20 points. Which essentially means that it made the project look worse.

## The app

`streamlit run app.py` opens two things:

- **Decision screen:** the results above, the top risk drivers and the stress test.
- **Feasibility calculator:** change the main inputs (price, land, plot ratio, construction, sales pace, payment plan, discount rate, hurdle) and see the IRR, NPV, peak funding, the sale price you'd need and the most you could pay for land. It runs one scenario at a time and doesn't rerun the 10,000-scenario analysis.

The app only needs the Excel file and `results.json`, so it runs without the DLD data.

## What's missing

- **Escrow.** In Dubai, the money buyers pay during construction goes into an escrow account and is released as the building progresses. My model lets that money pay for construction straight away, so peak funding is too low and the IRR is too high.
- **Finance costs and tax** aren't modelled.
- **Building faster probably costs more** (tighter schedules), but my model only changes timing, not cost, when construction is shorter.
- **Plot ratio is my assumption.** It moves land cost a lot: AED 28M at 5, 47M at 3.
- **Delays and cost overruns** are assumptions; the DLD data doesn't have them.
- **The forecast test** has only about 4–5 truly independent two-year periods since 2016.

## Next

- Let the app run the risk analysis live, not just one scenario.
- Make it work for any Dubai area, filling in prices, land and sales pace from the data where there's enough of it.
- Compare selling off-plan with waiting and selling after handover.
- Add escrow.
- Look at rents and yields by area, and whether projects sell faster where yields are higher.

## Running it

```
pip install -r requirements.txt
streamlit run app.py      # the app works straight away
```

To rebuild everything, download the DLD transactions (both CSVs) and the residential sale price index from the [DLD transactions page on Dubai Pulse](https://www.dubaipulse.gov.ae/data/dld-transactions/dld_transactions-open) into `data/raw/`, then:

```
python src/clean.py
pytest
```

and run the notebooks `02` to `05` in order. If you change the Excel file, save it in Excel before running the tests.

## Repo

```
app.py                     decision screen and calculator
model/jvc_fs_model.xlsx    Excel feasibility model
src/                       cleaning and the Python cash-flow model
notebooks/01–05            explore, clean, index, forecast, risk
tests/                     model and Excel parity tests
results.json               headline results
```
