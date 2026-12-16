"""Plotly charts for the app; the notebook figures use the same colors.

Policies keep one color each in every chart: this tool blue, the same-stock
flat average orange, the rule of thumb gray. Actual sales are dark gray, the
forecast blue. Risk is red. Labels and values stay in text colors; every
chart has a hover layer. One axis per chart.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go

BLUE, ORANGE, GRAY, RED = "#257de0", "#f47230", "#9a9a9a", "#ec4647"
TEXT, MUTED, GRID, ACTUAL = "#191919", "#666666", "#e6e6e6", "#4a4a4a"
POLICY_COLORS = {"tool": BLUE, "flat_same_stock": ORANGE, "rule_of_thumb": GRAY}
POLICY_NAMES = {"tool": "This tool", "flat_same_stock": "Same stock, flat average",
                "rule_of_thumb": "Reorder last month's sales"}


def _layout(fig: go.Figure, height: int = 340, legend: bool = True) -> go.Figure:
    fig.update_layout(
        template="plotly_white", height=height, margin=dict(l=10, r=10, t=10, b=10),
        font=dict(color=TEXT, size=13), showlegend=legend, hoverlabel=dict(font_size=13),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, title=None),
        bargap=0.3,
    )
    fig.update_xaxes(gridcolor=GRID, zerolinecolor=MUTED, tickfont=dict(color=MUTED))
    fig.update_yaxes(gridcolor=GRID, zerolinecolor=MUTED, tickfont=dict(color=MUTED))
    return fig


def demand_and_forecast(history: pd.Series, forecast: pd.Series, weeks_back: int = 78,
                        weeks_ahead: int = 26) -> go.Figure:
    """Weekly units sold and the forecast ahead, with a line at the planning date."""
    h = history.iloc[-weeks_back:]
    f = forecast.iloc[:weeks_ahead]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=h.index, y=h.values, name="Sold (one-off bulk sales capped)", mode="lines",
                             line=dict(color=ACTUAL, width=2),
                             hovertemplate="Week of %{x|%d %b %Y}: %{y:,.0f} units<extra></extra>"))
    fig.add_trace(go.Scatter(x=[h.index[-1], *f.index], y=[h.values[-1], *f.values], name="Forecast", mode="lines",
                             line=dict(color=BLUE, width=2, dash="dot"),
                             hovertemplate="Week of %{x|%d %b %Y}: %{y:,.0f} units forecast<extra></extra>"))
    fig.add_vline(x=f.index[0], line=dict(color=MUTED, width=1, dash="dash"))
    fig.add_annotation(x=f.index[0], y=1, yref="paper", text="Plan date", showarrow=False, xanchor="left",
                       yanchor="top", font=dict(color=MUTED, size=12))
    fig.update_yaxes(title="Units per week", rangemode="tozero")
    return _layout(fig)


def _project(start: float, demand: np.ndarray, arrivals: np.ndarray) -> np.ndarray:
    """Stock at the end of each week; demand that finds no stock is lost, not owed."""
    out, stock = np.empty(len(demand)), start
    for i, (d, a) in enumerate(zip(demand, arrivals)):
        stock = max(stock + a - d, 0.0)
        out[i] = stock
    return out


def stock_projection(position: float, forecast: pd.Series, reorder_point: float, safety_stock: float,
                     order_qty: float, lead_weeks: float, weeks: int = 20) -> go.Figure:
    """Expected stock week by week, without and with this week's order (lost sales, never below zero)."""
    f = forecast.iloc[:weeks]
    d = f.to_numpy(dtype=float)
    arrive = int(np.ceil(lead_weeks))
    added = np.where(np.arange(len(f)) == arrive, order_qty, 0.0)
    without = _project(max(position, 0.0), d, np.zeros(len(d)))
    with_order = _project(max(position, 0.0), d, added)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=f.index, y=without, name="Without an order", mode="lines",
                             line=dict(color=GRAY, width=2),
                             hovertemplate="%{x|%d %b}: %{y:,.0f} units<extra>Without an order</extra>"))
    if order_qty > 0:
        fig.add_trace(go.Scatter(x=f.index, y=with_order, name=f"With this week's order ({order_qty:,.0f})",
                                 mode="lines", line=dict(color=BLUE, width=2),
                                 hovertemplate="%{x|%d %b}: %{y:,.0f} units<extra>With the order</extra>"))
    empty = np.flatnonzero(without <= 0)
    if len(empty):
        x0 = f.index[empty[0]]
        fig.add_vline(x=x0, line=dict(color=RED, width=1, dash="dot"))
        fig.add_annotation(x=x0, y=1, yref="paper", text=f"Runs out {x0:%d %b}", showarrow=False,
                           xanchor="left", yanchor="top", xshift=4, font=dict(color=RED, size=12))
    if arrive < len(f) and order_qty > 0:
        fig.add_annotation(x=f.index[arrive], y=with_order[arrive], text="Order arrives", showarrow=True,
                           arrowhead=0, ax=30, ay=-20, font=dict(color=MUTED, size=12))
    fig.add_hline(y=safety_stock, line=dict(color=MUTED, width=1, dash="dot"))
    fig.add_annotation(x=f.index[-1], y=safety_stock, text="Safety stock", showarrow=False, xanchor="right",
                       yanchor="bottom", font=dict(color=MUTED, size=12))
    fig.update_yaxes(title="Units in stock (expected)", rangemode="tozero")
    return _layout(fig, height=300)


ABC_ORDER, XYZ_ORDER = ["A", "B", "C"], ["X", "Y", "Z"]
BLUES = ["#eaf2fc", "#cfe1f7", "#a8c9f0", "#79abe6", "#4d8fdd", "#257de0"]


def abc_xyz_matrix(plan: pd.DataFrame, value_col: str | None = "stock_value", currency: str = "£") -> go.Figure:
    """3x3 grid: number of products in each class (shade) and their stock value."""
    counts = plan.pivot_table(index="abc", columns="xyz", values="product_name", aggfunc="count") \
        .reindex(index=ABC_ORDER, columns=XYZ_ORDER).fillna(0)
    values = None
    if value_col and value_col in plan and plan[value_col].notna().any():
        values = plan.pivot_table(index="abc", columns="xyz", values=value_col, aggfunc="sum") \
            .reindex(index=ABC_ORDER, columns=XYZ_ORDER).fillna(0)
    text = [[f"{int(counts.loc[a, x])} product{'' if counts.loc[a, x] == 1 else 's'}" + (f"<br>{currency}{values.loc[a, x]:,.0f} in stock"
                                                    if values is not None else "")
             for x in XYZ_ORDER] for a in ABC_ORDER]
    fig = go.Figure(go.Heatmap(
        z=counts.values, x=["X: steady", "Y: variable", "Z: erratic"], y=["A: top 80% of revenue", "B: next 15%",
                                                                         "C: last 5%"],
        text=text, texttemplate="%{text}", textfont=dict(color=TEXT, size=13),
        colorscale=[[i / (len(BLUES) - 1), c] for i, c in enumerate(BLUES)], showscale=False, xgap=3, ygap=3,
        hovertemplate="%{y} / %{x}<br>%{text}<extra></extra>"))
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(side="top")
    return _layout(fig, height=300, legend=False)


COVER_BANDS = [(0, 2, "under 2"), (2, 4, "2-4"), (4, 8, "4-8"), (8, 13, "8-13"), (13, 26, "13-26"),
               (26, np.inf, "over 26")]


def cover_bands(plan: pd.DataFrame, currency: str = "£") -> go.Figure:
    """How many weeks the stock lasts: products and stock value per band."""
    p = plan[plan["forecast_4w"] > 0]
    labels, counts, values = [], [], []
    for lo, hi, name in COVER_BANDS:
        m = (p["cover_weeks"] >= lo) & (p["cover_weeks"] < hi)
        labels.append(name)
        counts.append(int(m.sum()))
        values.append(float(p.loc[m, "stock_value"].sum()))
    colors = [RED, BLUE, BLUE, BLUE, BLUE, ORANGE]
    fig = go.Figure(go.Bar(x=labels, y=counts, marker=dict(color=colors, cornerradius=4),
                           text=[f"{c}" for c in counts], textposition="outside", textfont=dict(color=TEXT),
                           customdata=values,
                           hovertemplate="%{x} weeks: %{y} products, " + currency
                           + "%{customdata:,.0f} in stock<extra></extra>"))
    fig.update_xaxes(title="Weeks the stock lasts at the forecast rate")
    fig.update_yaxes(title="Products", rangemode="tozero")
    return _layout(fig, height=300, legend=False)


def supplier_orders(po: pd.DataFrame, currency: str = "£") -> go.Figure:
    g = po.groupby("supplier").agg(value=("order_value", "sum"), lines=("sku", "count")) \
        .sort_values("value")
    fig = go.Figure(go.Bar(y=g.index, x=g["value"], orientation="h", marker=dict(color=BLUE, cornerradius=4),
                           text=[f"{currency}{v:,.0f}" for v in g["value"]], textposition="outside",
                           textfont=dict(color=TEXT), customdata=g["lines"],
                           hovertemplate="%{y}: " + currency + "%{x:,.0f} in %{customdata} lines<extra></extra>"))
    fig.update_xaxes(title=f"Order value ({currency})", range=[0, g["value"].max() * 1.25])
    return _layout(fig, height=max(220, 50 * len(g) + 60), legend=False)


def simulation_fill(weekly: pd.DataFrame, season_weeks=None, season_label: str = "Peak season") -> go.Figure:
    """Share of weekly demand served from stock, one line per policy; peak weeks shaded."""
    fig = go.Figure()
    lowest = 1.0
    for name in ("rule_of_thumb", "flat_same_stock", "tool"):
        w = weekly[weekly["policy"] == name]
        rate = (w["served"] / w["demand"].where(w["demand"] > 0)).fillna(1.0)
        lowest = min(lowest, float(rate.min()))
        fig.add_trace(go.Scatter(x=w["week"], y=rate, name=POLICY_NAMES[name], mode="lines",
                                 line=dict(color=POLICY_COLORS[name], width=2.5 if name == "tool" else 2),
                                 hovertemplate="Week of %{x|%d %b}: %{y:.0%} of demand served<extra>"
                                 + POLICY_NAMES[name] + "</extra>"))
    if season_weeks is not None and len(season_weeks):
        weeks = pd.DatetimeIndex(sorted(season_weeks))
        runs = (weeks.to_series().diff() != pd.Timedelta(weeks=1)).cumsum()
        for i, (_, run) in enumerate(weeks.to_series().groupby(runs.to_numpy())):
            fig.add_vrect(x0=run.iloc[0] - pd.Timedelta(days=3), x1=run.iloc[-1] + pd.Timedelta(days=3),
                          fillcolor=ORANGE, opacity=0.05, line_width=0)
            if i == 0:
                fig.add_annotation(x=run.iloc[0], y=0, yref="paper", text=f"Peak: {season_label}", showarrow=False,
                                   xanchor="left", yanchor="bottom", font=dict(color=MUTED, size=12))
    floor = min(0.4, np.floor((lowest - 0.05) * 10) / 10)
    fig.update_yaxes(title="Demand served from stock", tickformat=".0%", range=[max(floor, 0), 1.02])
    return _layout(fig)


def simulation_bars(summary: pd.DataFrame, metric: str, title: str, currency: str = "£") -> go.Figure:
    """One metric per policy (e.g. lost sales value, average stock value)."""
    order = ["rule_of_thumb", "flat_same_stock", "tool"]
    s = summary.loc[order, metric]
    fig = go.Figure(go.Bar(x=[POLICY_NAMES[p] for p in order], y=s.values,
                           marker=dict(color=[POLICY_COLORS[p] for p in order], cornerradius=4),
                           text=[f"{currency}{v / 1000:,.0f}k" for v in s.values], textposition="outside",
                           textfont=dict(color=TEXT),
                           hovertemplate="%{x}: " + currency + "%{y:,.0f}<extra></extra>"))
    fig.update_yaxes(title=title, range=[0, s.max() * 1.2])
    return _layout(fig, height=280, legend=False)


def location_cover(locations: pd.DataFrame, sku: str) -> go.Figure:
    g = locations[locations["sku"] == sku]
    colors = [RED if c < 2 else ORANGE if c > 8 else BLUE for c in g["cover_weeks"]]
    fig = go.Figure(go.Bar(x=g["location"], y=g["cover_weeks"], marker=dict(color=colors, cornerradius=4),
                           text=[f"{c:.1f} wk" for c in g["cover_weeks"]], textposition="outside",
                           textfont=dict(color=TEXT), customdata=g["on_hand"],
                           hovertemplate="%{x}: %{y:.1f} weeks (%{customdata:,.0f} units)<extra></extra>"))
    fig.update_yaxes(title="Weeks of stock", range=[0, max(g["cover_weeks"].max() * 1.25, 4)])
    return _layout(fig, height=260, legend=False)
