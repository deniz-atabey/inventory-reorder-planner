"""Builds notebooks/case_study.ipynb (run from the repo root)."""
import nbformat as nbf

nb = nbf.v4.new_notebook()
C = []
md = lambda s: C.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: C.append(nbf.v4.new_code_cell(s.strip()))

md(r"""
# Inventory Reorder Planner: case study

**Question.** A wholesaler reorders 200 products from six suppliers every week. Which products need an order
*this week*, how much, and does a forecast-based policy actually beat the rule most small shops use,
"reorder what you sold last month"?

**Data.** Weekly demand is **real**: the UCI *Online Retail II* dataset (D. Chen, CC BY 4.0,
[doi:10.24432/C5CG6D](https://doi.org/10.24432/C5CG6D)), a UK online gift wholesaler, Dec 2009 – Dec 2011.
Suppliers, lead times, costs, case packs, three warehouses and today's stock are **synthetic**
(`scripts/prepare_demo.py`, fixed seed), with five situations planted on purpose and written to an answer key.

This notebook runs the same engine as the app (`stock_kit`), so every number here matches the app,
the Excel workbook and the README.
""")

code(r"""
import json
import sys
from pathlib import Path

ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
sys.path.insert(0, str(ROOT))

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from stock_kit import forecast as F
from stock_kit.demand import week_of_year
from stock_kit.engine import load_demo, run
from stock_kit.simulate import POLICY_LABELS

FIG = ROOT / "notebooks" / "figures"
FIG.mkdir(parents=True, exist_ok=True)
BLUE, ORANGE, GRAY, DARK, RED, MUTED, GRID = "#257de0", "#f47230", "#9a9a9a", "#4a4a4a", "#ec4647", "#666666", "#e6e6e6"
plt.rcParams.update({"figure.dpi": 110, "savefig.dpi": 150, "font.size": 10, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.grid": True, "grid.color": GRID, "axes.axisbelow": True,
                     "axes.edgecolor": "#bbbbbb", "axes.titleweight": "bold", "axes.titlesize": 11,
                     "axes.titlelocation": "left"})
pd.set_option("display.float_format", lambda x: f"{x:,.2f}")

inputs = load_demo()
r = run(inputs)
s = r.summary
print(f"{s['products']} products, {s['weeks']} weeks of sales ({s['history_start']:%d %b %Y} – "
      f"{r.decision - pd.Timedelta(days=1):%d %b %Y}); plan for the week of {r.decision:%d %b %Y}")
for n in r.notes:
    print("-", n)
""")

md(r"""
## 1. The data: a strong season and lumpy wholesale orders

Two things shape every decision below.

* **Season.** Gift wholesale peaks from September to November, ahead of Christmas.
* **Lumpy orders.** A few one-off bulk orders, up to tens of thousands of units in a single line, would
  inflate any average. A line more than 10× the product's usual line *and* above its 99th percentile
  counts at that percentile. The data check reports how many lines and units this touches; nothing is
  silently dropped.
""")

code(r"""
lines = r.demand.lines
weekly_raw = lines.assign(week=lines["date"] - pd.to_timedelta(lines["date"].dt.day_of_week, unit="D")) \
    .groupby("week")[["quantity", "demand_qty"]].sum()
weekly_raw["quantity"] = lines[lines["quantity"] > 0].assign(
    week=lambda d: d["date"] - pd.to_timedelta(d["date"].dt.day_of_week, unit="D")).groupby("week")["quantity"].sum()

fig, ax = plt.subplots(figsize=(10, 3.6))
ax.plot(weekly_raw.index, weekly_raw["quantity"] / 1e3, color=GRAY, lw=1.2, label="Units sold, as recorded")
ax.plot(weekly_raw.index, weekly_raw["demand_qty"] / 1e3, color=DARK, lw=2, label="Demand used for planning (one-off bulk lines capped)")
for y in (2010, 2011):
    ax.axvspan(pd.Timestamp(f"{y}-09-01"), pd.Timestamp(f"{y}-11-30"), color=ORANGE, alpha=0.08, lw=0)
    ax.text(pd.Timestamp(f"{y}-09-05"), ax.get_ylim()[1] * 0.97, "Sep–Nov", color=MUTED, va="top", fontsize=9)
ax.set_ylabel("Thousand units per week")
ax.set_title("Weekly demand, 200 demo products")
ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(0, -0.12), ncol=2)
fig.savefig(FIG / "01_weekly_demand.png", bbox_inches="tight")
plt.show()

u = lines[lines["unusual"]]
print(f"Capped lines: {len(u):,} of {len(lines):,}; units above the cap: {(u['quantity'] - u['demand_qty']).sum():,.0f} "
      f"({(u['quantity'] - u['demand_qty']).sum() / lines['quantity'].clip(lower=0).sum():.0%} of units sold)")
print(f"Largest single line: {lines['quantity'].max():,.0f} units")
""")

md(r"""
## 2. Measuring the season without a heavy model

Two years of weekly data are too short for a weekly Holt-Winters model: it needs two full seasons before
the first test week. Instead each week's demand is divided by its centred yearly average, then averaged by
week of the year and smoothed. The pattern is measured on the product's category, or on the whole store
for small categories; products with more than 60 weeks of their own history blend in their own pattern
half and half. Every forecast method then works on demand with the season taken out and puts the season of
the weeks ahead back in.
""")

code(r"""
total = r.demand.network.sum(axis=0).to_numpy()[None, :]
woy = week_of_year(r.demand.weeks)
store = F._profile(total, woy)[0]
fig, ax = plt.subplots(figsize=(10, 3.2))
ax.axhline(1, color=MUTED, lw=1, ls=":")
ax.plot(np.arange(1, 53), store, color=BLUE, lw=2)
months = pd.date_range("2011-01-01", periods=12, freq="MS")
ax.set_xticks(months.isocalendar().week.to_numpy(), [m.strftime("%b") for m in months])
ax.set_ylabel("Demand vs a normal week")
ax.set_title("Store season profile: how busy each week of the year is (1.0 = average week)")
top = int(np.argmax(store))
ax.annotate(f"Peak: {store[top]:.1f}× a normal week, at the turn of November and December", xy=(top + 1, store[top]),
            xytext=(top - 22, store[top] * 0.97), color=DARK, va="center", arrowprops=dict(arrowstyle="-", color=MUTED))
oct_nov = store[week_of_year(pd.date_range("2011-10-03", "2011-11-28", freq="W-MON"))]
print(f"October–November weeks run at {oct_nov.min():.2f}× to {oct_nov.max():.2f}× a normal week")
fig.savefig(FIG / "02_season_profile.png", bbox_inches="tight")
plt.show()
""")

md(r"""
## 3. Does the season-aware forecast help? A backtest on the 2011 peak

Every Monday from 5 Sep to 7 Nov 2011, each approach forecasts the next 4 weeks for every product, seeing
only the weeks before that Monday. The season profile is built only from data before the first test week.
**WAPE** is total absolute error divided by units sold (lower is better); **bias** is total forecast minus
total sold, as a share of sold (negative means the forecast was too low, which means stockouts).
""")

code(r"""
weeks = r.demand.weeks
y = r.demand.network.to_numpy()
ext = pd.date_range(weeks[0], periods=len(weeks) + 104, freq="W-MON")
cats = inputs.card.set_index("sku").reindex(r.demand.network.index)["category"]
prep = F.prepare(y, week_of_year(ext), cats)
origins = [weeks.get_loc(w) for w in pd.date_range("2011-09-05", "2011-11-07", freq="W-MON")]

def score(fn):
    err = signed = sold = 0.0
    for o in origins:
        f4, a4 = fn(o), y[:, o:o + 4].sum(axis=1)
        err += np.abs(f4 - a4).sum(); signed += (f4 - a4).sum(); sold += a4.sum()
    return err / sold, signed / sold

approaches = {
    "This tool: best method per product, season-aware": lambda o: F.select_and_forecast(prep, o, 4).forecast.sum(axis=1),
    "Flat 8-week average": lambda o: y[:, o - 8:o].mean(axis=1) * 4,
    "Last 4 weeks' sales (rule of thumb)": lambda o: y[:, o - 4:o].sum(axis=1),
}
bt = pd.DataFrame([(k, *score(fn)) for k, fn in approaches.items()], columns=["approach", "WAPE", "bias"]).set_index("approach")
bt.style.format({"WAPE": "{:.1%}", "bias": "{:+.1%}"})
""")

code(r"""
fig, axes = plt.subplots(1, 2, figsize=(11, 2.6), sharey=True, gridspec_kw={"wspace": 0.25})
colors = [BLUE, ORANGE, GRAY]
for ax, col, title in [(axes[0], "WAPE", "Error (WAPE): lower is better"),
                       (axes[1], "bias", "Bias: below 0 = forecast too low")]:
    ax.barh(bt.index[::-1], bt[col][::-1], color=colors[::-1], height=0.6)
    for i, v in enumerate(bt[col][::-1]):
        ax.text(v + (0.004 if v >= 0 else -0.004), i, f"{v:+.1%}" if col == "bias" else f"{v:.1%}",
                va="center", ha="left" if v >= 0 else "right", color=DARK, fontsize=9)
    ax.axvline(0, color=MUTED, lw=1)
    ax.set_title(title)
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.grid(axis="y", visible=False)
lo = min(bt["bias"].min() * 1.35, -0.05)
axes[1].set_xlim(lo, max(bt["bias"].max() * 1.6, 0.08))
axes[0].set_xlim(0, bt["WAPE"].max() * 1.2)
fig.suptitle("4-week-ahead forecasts during the Sep–Nov 2011 peak, 200 products", x=0.01, y=1.06, ha="left", fontweight="bold")
fig.savefig(FIG / "03_backtest_peak.png", bbox_inches="tight")
plt.show()
""")

md(r"""
The flat averages run behind a rising season: they come in too low week after week during the climb,
and in stock terms that is exactly when shelves empty. The season-aware forecast has lower error and
about half the under-forecast. (Forecasting a wholesaler's single products four weeks ahead stays hard:
even the best approach misses by about a third of units sold in the peak, which is what the safety stock
is sized for.)

## 4. From forecast to order

| Step | Rule |
|---|---|
| ABC | revenue over the last 52 weeks: A = first 80%, B = next 15%, C = last 5% |
| XYZ | variation of weekly demand once the season is taken out: X < 0.5, Y < 1.0, Z above |
| Service level | A 98%, B 95%, C 90% (chance of not running out before the next delivery) |
| Safety stock | z × √((L+R)·σ² + d²·σL²), with σ the backtest error as a share of demand, so it grows in the season |
| Reorder point | forecast demand over lead time + review week + safety stock |
| Order-up-to | reorder point + forecast demand over the 4-week order cycle |
| Order | below the reorder point: up to the target, rounded up to case pack and MOQ; none if the season ends before the delivery |
""")

code(r"""
p = r.plan
mix = pd.crosstab(p["abc"], p["xyz"], margins=True, margins_name="All")
print("Products by class:")
display(mix)
show = ["product_name", "abc_xyz", "supplier", "lead_time_weeks", "forecast_4w", "safety_stock", "reorder_point",
        "order_up_to", "position", "order_qty"]
p.loc[["84879", "22086", "20725"], show]
""")

md(r"""
Three products show the three behaviours: **84879** (an A item with an 8-week lead time and less than a
week of stock) needs a large order now; **22086** (a Christmas paper chain in December) gets *no*
order, because its season ends before a delivery could arrive; **20725** is rounded up to its supplier's
minimum order, which the findings flag.

## 5. The value test: replaying the last 26 weeks on real demand

The last 26 weeks (6 Jun – 28 Nov 2011, the whole autumn peak included) are replayed week by week. Each
week every policy sees only the past, orders, and receives its orders after each product's lead time;
demand that finds no stock is lost. Three policies start from the same stock:

* **Rule of thumb:** every 4 weeks, reorder last 4 weeks' sales.
* **Same stock, flat average:** order up to K × the 4-week average, with K tuned so that it holds
  *exactly the same average stock value* as the tool. Any gap between it and the tool is the forecast
  and the class-based safety stock, not extra money in stock.
* **This tool:** re-picks the forecast method every week and follows the policy above.
""")

code(r"""
sim = r.simulation
sm = sim.summary.rename(index=POLICY_LABELS)
tab = sm[["fill_rate_all", "fill_rate_season", "lost_value_all", "lost_value_season", "avg_stock_value_all"]]
tab.columns = ["Demand served", "Served, Sep–Nov", "Lost sales £", "Lost sales £, Sep–Nov", "Average stock £"]
tab.style.format({"Demand served": "{:.1%}", "Served, Sep–Nov": "{:.1%}", "Lost sales £": "£{:,.0f}",
                  "Lost sales £, Sep–Nov": "£{:,.0f}", "Average stock £": "£{:,.0f}"})
""")

code(r"""
w = sim.weekly.copy()
w = w.groupby(["week", "policy"])[["demand", "served"]].sum().reset_index()
w["fill"] = w["served"] / w["demand"]
end = {}
fig, ax = plt.subplots(figsize=(10, 3.8))
ax.axvspan(sim.season_start, w["week"].max(), color=ORANGE, alpha=0.07, lw=0)
for pol, color in [("rule_of_thumb", GRAY), ("flat_same_stock", ORANGE), ("tool", BLUE)]:
    d = w[w["policy"] == pol]
    ax.plot(d["week"], d["fill"], color=color, lw=2.2 if pol == "tool" else 1.6)
    end[pol] = (d["week"].iloc[-1], d["fill"].iloc[-1], color)
names = {"rule_of_thumb": "Rule of thumb", "flat_same_stock": "Same stock, flat average", "tool": "This tool"}
placed = []
for pol, (x, yv, color) in sorted(end.items(), key=lambda kv: -kv[1][1]):
    yl = min([yv] + [p - 0.035 for p in placed])
    placed.append(yl)
    ax.text(x + pd.Timedelta(days=4), yl, names[pol], color=color, va="center", fontsize=9,
            fontweight="bold" if pol == "tool" else "normal")
import matplotlib.dates as mdates
ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
ax.set_ylabel("Demand served from stock")
ax.set_title("Share of each week's demand served from stock, three policies on the same real demand")
ax.text(sim.season_start + pd.Timedelta(days=3), ax.get_ylim()[0] + 0.01, "Peak season", color=MUTED, fontsize=9)
ax.set_xlim(w["week"].min(), w["week"].max() + pd.Timedelta(days=55))
fig.savefig(FIG / "04_policy_test.png", bbox_inches="tight")
plt.show()

t, f, rt = sim.summary.loc["tool"], sim.summary.loc["flat_same_stock"], sim.summary.loc["rule_of_thumb"]
print(f"Peak season, same average stock: the tool loses {1 - t['lost_value_season'] / f['lost_value_season']:.0%} "
      f"less in sales than the flat average (£{t['lost_value_season']:,.0f} vs £{f['lost_value_season']:,.0f}).")
print(f"Against the rule of thumb: {t['fill_rate_season']:.1%} vs {rt['fill_rate_season']:.1%} of peak demand served, "
      f"with {t['avg_stock_value_all'] / rt['avg_stock_value_all']:.1f}× the average stock.")
print(f"Average stock in Sep–Nov: tool £{t['avg_stock_value_season']:,.0f}, flat £{f['avg_stock_value_season']:,.0f}; "
      f"over all 26 weeks: £{t['avg_stock_value_all']:,.0f} vs £{f['avg_stock_value_all']:,.0f}.")
""")

md(r"""
**Reading it honestly.** The rule of thumb holds about half the stock of the other two, so part of its
gap is simply less stock; it is the policy many shops run, which is why it is shown. The fair comparison
is the middle line: with the *same* average money in stock over the 26 weeks, the season-aware forecast and
class-based safety stock keep serving the peak while the flat average slips. The tool does not hold more
stock overall; it holds it at a different time, building up ahead of the peak (its average stock in
Sep–Nov is higher than the flat policy's, and lower before), which is the whole point of forecasting the
season.

## 6. This week's plan, and whether the tool finds what was planted
""")

code(r"""
cur = r.settings["currency"]
print(f"Order this week: {cur}{s['order_value']:,.0f} in {s['order_lines']} lines from {s['suppliers_to_order']} suppliers")
print(f"At risk of running out before a delivery: {s['stockout_risk']} products ({s['stockout_risk_a']} A items)")
print(f"Stock value {cur}{s['stock_value']:,.0f}; tied up beyond 26 weeks or not selling: "
      f"{cur}{s['excess_value'] + s['dead_stock_value']:,.0f}; transfers: {s['transfers']}")
print(f"Forecast error, last 12 weeks: {s['wape']:.0%} WAPE")

key = json.loads((ROOT / "sample_data" / "answer_key" / "stories.json").read_text())["stories"]
found = {rule: set(r.findings.loc[r.findings["rule"] == rule, "sku"]) for rule in key}
found["transfer"] = set(r.transfers["sku"])
rows = [(rule, v["planted"], len(v["skus"]), len(set(v["skus"]) & found[rule])) for rule, v in key.items()]
pd.DataFrame(rows, columns=["story", "what was planted", "planted", "found"]).set_index("story")
""")

code(r"""
r.cards[["title", "count", "impact", "impact_label"]].assign(impact=lambda d: d["impact"].map(lambda v: f"{cur}{v:,.0f}"))
""")

md(r"""
The tool also finds situations nobody planted: Christmas items that sold well into early December now
hold 40+ weeks of stock at the post-season rate (they will sell again next autumn, but the cash waits),
and a few erratic A items whose safety stock is expensive.

## 7. Limits

* **What is real and what is not.** Demand, the season and the policy test are real UCI data. Stock,
  suppliers, lead times, costs, case packs and the five planted situations (stockout risk, excess cover,
  transfer, MOQ excess, dead stock) are synthetic, so their counts reflect the generator, not a real
  warehouse.
* **Lost sales are measured against recorded demand.** In the real business a stockout may have pushed
  customers to wait or buy a substitute; the simulation counts it as lost.
* **Two years is short.** The season profile carries one or two observations per week of the year; it is
  smoothed and pooled by category for that reason, and the forecast still errs by 28% of
  units sold (WAPE over the last 12 weeks, 4 weeks ahead).
* **Intermittent demand.** Slow C items with many zero weeks would suit Croston-type methods, not built
  here; their service level is the lowest, so their stock is small.
""")

nb["cells"] = C
nb["metadata"]["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
nbf.write(nb, "notebooks/case_study.ipynb")
print("written")
