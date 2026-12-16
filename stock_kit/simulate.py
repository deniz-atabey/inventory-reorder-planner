"""Replay the last weeks with three ordering policies against what really sold.

All policies start from the same stock (``start_cover_weeks`` of recent demand
on hand, plus one week of demand arriving in each lead-time week) and face the
same real weekly demand; demand that finds no stock is lost. Deliveries
arrive after the product's lead time (rounded to whole weeks).

- rule_of_thumb: every ``naive_every_weeks`` weeks, order what sold in the
  last ``naive_every_weeks`` weeks (rounded to case pack and MOQ). What many
  small sellers do.
- flat_same_stock: every week, top stock up to K weeks of the last 4 weeks'
  average sales, with K set so that the average stock value equals the tool's.
  Same money in stock, no forecast: isolates what the forecast adds.
- tool: every week, re-run the forecast selection with only the weeks seen so
  far, compute reorder point and order-up-to level, order below the reorder point.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from stock_kit.forecast import Prepared, select_and_forecast
from stock_kit.policy import order_quantity, policy_levels

POLICIES = ("rule_of_thumb", "flat_same_stock", "tool")
POLICY_LABELS = {
    "rule_of_thumb": "Rule of thumb: reorder last month's sales",
    "flat_same_stock": "Same stock, flat 4-week average",
    "tool": "This tool's plan",
}


@dataclass
class Simulation:
    weekly: pd.DataFrame      # week x policy: demand, served, lost, lost_value, stock_value
    summary: pd.DataFrame     # policy x metrics (whole window and the season part)
    by_product: pd.DataFrame  # sku x policy fill rates
    start: pd.Timestamp
    end: pd.Timestamp
    flat_weeks: float         # K found for flat_same_stock
    season_start: pd.Timestamp | None   # first week of the peak months in the window (None: no such week)
    season_weeks: pd.DatetimeIndex      # the weeks counted as peak
    season_label: str                   # e.g. "Sep-Nov"


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def peak_label(months) -> str:
    """[9, 10, 11] -> "Sep-Nov"; [11, 12, 1] -> "Nov-Jan"; [3, 7] -> "Mar, Jul"."""
    ms = sorted({int(m) for m in months})
    if not ms:
        return "no peak months"
    if len(ms) == 1:
        return MONTHS[ms[0] - 1]
    for start in ms:  # a run of consecutive months, possibly across the new year
        run = [((start - 1 + i) % 12) + 1 for i in range(len(ms))]
        if sorted(run) == ms:
            return f"{MONTHS[run[0] - 1]}-{MONTHS[run[-1] - 1]}"
    return ", ".join(MONTHS[m - 1] for m in ms)


@dataclass
class _Case:
    y: np.ndarray
    start: int
    n_weeks: int
    lead: np.ndarray
    case: np.ndarray
    moq: np.ndarray
    cost: np.ndarray


def _rounded(qty: np.ndarray, case: np.ndarray, moq: np.ndarray) -> np.ndarray:
    moq_cases = np.ceil(moq / case) * case
    return np.where(qty > 0, np.maximum(np.ceil(qty / case) * case, moq_cases), 0.0)


def _run(c: _Case, decide, start_cover: float) -> dict[str, np.ndarray]:
    """One policy through the window. ``decide(k, t, on_hand, on_order, served)`` returns order quantities."""
    y, n = c.y, c.y.shape[0]
    rows = np.arange(n)
    recent = y[:, c.start - 8:c.start].mean(axis=1)
    pipe = np.zeros((n, c.n_weeks + c.lead.max() + 2))
    for i in range(n):
        pipe[i, :c.lead[i]] = recent[i]
    on_hand = recent * start_cover
    served = np.zeros((n, c.n_weeks))
    lost = np.zeros((n, c.n_weeks))
    stock = np.zeros((n, c.n_weeks))
    for k in range(c.n_weeks):
        t = c.start + k
        on_hand = on_hand + pipe[:, k]
        sv = np.minimum(on_hand, y[:, t])
        on_hand = on_hand - sv
        served[:, k], lost[:, k], stock[:, k] = sv, y[:, t] - sv, on_hand
        if k < c.n_weeks - 1:
            qty = decide(k, t, on_hand, pipe[:, k + 1:].sum(axis=1), served)
            pipe[rows, k + 1 + c.lead] += qty
    return {"served": served, "lost": lost, "stock": stock}


def simulate(prep: Prepared, weeks: pd.DatetimeIndex, skus: pd.Index, card: pd.DataFrame, z: np.ndarray,
             settings: dict) -> Simulation | None:
    cfg, pol = settings["simulation"], settings["policy"]
    y = prep.y
    t_end = y.shape[1]
    n_weeks = min(cfg["weeks"], t_end - 30)
    if n_weeks < 8:
        return None
    lead = np.maximum(np.round(card["lead_time_weeks"].to_numpy(dtype=float)), 1).astype(int)
    c = _Case(y, t_end - n_weeks, n_weeks, lead, np.maximum(card["case_pack"].to_numpy(dtype=float), 1),
              card["moq"].to_numpy(dtype=float), card["unit_cost"].to_numpy(dtype=float))
    lead_sd = card["lead_time_sd_weeks"].to_numpy(dtype=float)
    price = card["unit_price"].to_numpy(dtype=float)
    every = int(cfg["naive_every_weeks"])
    horizon = int(lead.max() + pol["review_weeks"] + pol["order_cycle_weeks"] + 2)
    start_cover = cfg["start_cover_weeks"]

    def tool(k, t, on_hand, on_order, served):
        sel = select_and_forecast(prep, t + 1, horizon, settings["demand"]["backtest_weeks"])
        lv = policy_levels(sel.forecast, sel.rel_sigma, lead.astype(float), lead_sd, z,
                           pol["review_weeks"], pol["order_cycle_weeks"])
        return order_quantity(on_hand + on_order, lv["reorder_point"], lv["order_up_to"], c.case, c.moq,
                              lv["after_season"])["order_qty"]

    def rule(k, t, on_hand, on_order, served):
        if (k + 1) % every:
            return np.zeros(len(on_hand))
        return _rounded(served[:, max(0, k + 1 - every):k + 1].sum(axis=1), c.case, c.moq)

    def flat(weeks_k):
        def decide(k, t, on_hand, on_order, served):
            avg = y[:, t - 3:t + 1].mean(axis=1)
            gap = avg * weeks_k - on_hand - on_order
            return _rounded(np.where(gap > 0, gap, 0.0), c.case, c.moq)
        return decide

    def avg_value(res):
        return (res["stock"] * c.cost[:, None]).sum(axis=0).mean()

    results = {"rule_of_thumb": _run(c, rule, start_cover), "tool": _run(c, tool, start_cover)}
    target = avg_value(results["tool"])
    lo, hi = 1.0, 40.0
    for _ in range(25):  # K so that the flat policy holds the same average stock value
        mid = (lo + hi) / 2
        if avg_value(_run(c, flat(mid), start_cover)) < target:
            lo = mid
        else:
            hi = mid
    k_flat = (lo + hi) / 2
    results["flat_same_stock"] = _run(c, flat(k_flat), start_cover)

    sim_weeks = weeks[c.start:]
    peak = [int(m) for m in cfg.get("peak_months", [9, 10, 11])]
    season = np.asarray(sim_weeks.month.isin(peak))
    season_start = sim_weeks[season][0] if season.any() else None
    demand = y[:, c.start:]
    weekly, summary, by_product = [], [], {}
    for name in POLICIES:
        r = results[name]
        weekly.append(pd.DataFrame({
            "week": sim_weeks, "policy": name, "demand": demand.sum(axis=0),
            "served": r["served"].sum(axis=0), "lost": r["lost"].sum(axis=0),
            "lost_value": (r["lost"] * price[:, None]).sum(axis=0),
            "stock_value": (r["stock"] * c.cost[:, None]).sum(axis=0)}))
        row = {"policy": name}
        for part, mask in (("all", np.ones(n_weeks, bool)), ("season", season)):
            if not mask.any():  # no peak week in the window: nothing to report for it
                for m in ("fill_rate", "lost_units", "lost_value", "stockout_weeks", "avg_stock_value"):
                    row[f"{m}_{part}"] = np.nan
                continue
            d, sv = demand[:, mask], r["served"][:, mask]
            row[f"fill_rate_{part}"] = sv.sum() / d.sum() if d.sum() else 1.0
            row[f"lost_units_{part}"] = (d - sv).sum()
            row[f"lost_value_{part}"] = ((d - sv) * price[:, None]).sum()
            row[f"stockout_weeks_{part}"] = int(((d - sv) > 0.5).sum())
            row[f"avg_stock_value_{part}"] = (r["stock"][:, mask] * c.cost[:, None]).sum(axis=0).mean()
        summary.append(row)
        with np.errstate(divide="ignore", invalid="ignore"):
            by_product[name] = np.where(demand.sum(axis=1) > 0, r["served"].sum(axis=1) / demand.sum(axis=1), np.nan)
    return Simulation(pd.concat(weekly, ignore_index=True), pd.DataFrame(summary).set_index("policy"),
                      pd.DataFrame(by_product, index=skus), sim_weeks[0], sim_weeks[-1], k_flat, season_start,
                      sim_weeks[season], peak_label(peak))
