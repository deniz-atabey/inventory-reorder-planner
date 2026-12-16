"""From sale lines to clean weekly demand.

- One-off bulk sales: a line larger than ``unusual_multiple`` x the product's
  median line and above its ``unusual_quantile`` counts at that quantile. The
  rest of the line is reported as unusual demand, not planned for.
- A half-finished last week (fewer trading days than a normal week) is left
  out, and the plan is made for the Monday after the last full week.
- Weekly totals are computed in DuckDB (``sql/weekly_demand.sql``).
"""

from __future__ import annotations

from dataclasses import dataclass

import duckdb
import numpy as np
import pandas as pd

from stock_kit.schema import ROOT

SQL = ROOT / "sql"


def flag_unusual(lines: pd.DataFrame, multiple: float, quantile: float) -> pd.DataFrame:
    """Add ``demand_qty`` (capped) and ``unusual`` (bool) to sale lines."""
    out = lines.copy()
    pos = out["quantity"] > 0
    g = out.loc[pos].groupby("sku")["quantity"]
    med = g.transform("median")
    cap = g.transform(lambda x: x.quantile(quantile))
    unusual = (out.loc[pos, "quantity"] > multiple * med) & (out.loc[pos, "quantity"] > cap)
    out["unusual"] = False
    out.loc[unusual.index, "unusual"] = unusual
    out["demand_qty"] = out["quantity"].clip(lower=0).astype(float)
    out.loc[unusual[unusual].index, "demand_qty"] = cap[unusual]
    return out


def last_full_week(lines: pd.DataFrame) -> tuple[pd.Timestamp, bool]:
    """Monday the plan is made for, and whether a half week at the end was left out."""
    days = lines["date"].drop_duplicates()
    week = days - pd.to_timedelta(days.dt.day_of_week, unit="D")
    per_week = days.groupby(week).size()
    last = per_week.index.max()
    normal = per_week.iloc[:-1].median() if len(per_week) > 1 else per_week.iloc[-1]
    partial = bool(per_week.iloc[-1] < normal)
    decision = last if partial else last + pd.Timedelta(weeks=1)
    return pd.Timestamp(decision), partial


@dataclass
class Demand:
    weeks: pd.DatetimeIndex          # full history, Monday dates, oldest first
    decision: pd.Timestamp           # the Monday the plan is for
    network: pd.DataFrame            # sku x week: demand, all locations
    by_location: pd.DataFrame        # (sku, location) x week: demand
    weekly: pd.DataFrame             # long table from weekly_demand.sql
    lines: pd.DataFrame              # sale lines with demand_qty and unusual
    partial_week_dropped: bool


def weekly_demand(lines: pd.DataFrame, settings: dict) -> Demand:
    cfg = settings["demand"]
    flagged = flag_unusual(lines, cfg["unusual_multiple"], cfg["unusual_quantile"])
    decision, partial = last_full_week(flagged)
    con = duckdb.connect()
    con.register("lines", flagged[["sku", "location", "date", "quantity", "demand_qty", "unit_price"]]
                 .assign(unit_price=flagged["unit_price"].fillna(0)))
    weekly = con.execute((SQL / "weekly_demand.sql").read_text(), [decision.date()]).df()
    con.close()
    weekly["week"] = pd.to_datetime(weekly["week"])
    first = weekly["week"].min()
    weeks = pd.date_range(first, decision - pd.Timedelta(weeks=1), freq="W-MON")
    network = (weekly.groupby(["sku", "week"])["demand"].sum().unstack(fill_value=0.0)
               .reindex(columns=weeks, fill_value=0.0))
    by_loc = (weekly.set_index(["sku", "location", "week"])["demand"].unstack(fill_value=0.0)
              .reindex(columns=weeks, fill_value=0.0))
    return Demand(weeks, decision, network.sort_index(), by_loc.sort_index(), weekly,
                  flagged[flagged["date"] < decision], partial)


def abc_rank(weekly: pd.DataFrame, since: pd.Timestamp) -> pd.DataFrame:
    con = duckdb.connect()
    con.register("weekly", weekly)
    out = con.execute((SQL / "abc_rank.sql").read_text(), [since.date()]).df()
    con.close()
    return out.set_index("sku")


def week_of_year(weeks: pd.DatetimeIndex) -> np.ndarray:
    """ISO week 1-52 (week 53 folded into 52), as 0-based index."""
    return np.minimum(weeks.isocalendar().week.to_numpy(dtype=int), 52) - 1
