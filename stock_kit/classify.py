"""ABC (who carries the revenue) and XYZ (how steady the demand is)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from stock_kit.demand import abc_rank


def abc_xyz(weekly: pd.DataFrame, network: pd.DataFrame, decision: pd.Timestamp, settings: dict) -> pd.DataFrame:
    """One row per SKU: revenue_52w, share, abc, cv, xyz, class (e.g. 'AX')."""
    cfg = settings["classification"]
    since = decision - pd.Timedelta(weeks=52)
    ranks = abc_rank(weekly, since).reindex(network.index)
    ranks["revenue"] = ranks["revenue"].fillna(0.0)
    if ranks["revenue"].sum() == 0:  # no prices anywhere: rank by units instead
        units = network.loc[:, network.columns >= since].sum(axis=1)
        order = units.sort_values(ascending=False)
        ranks["share"] = order / max(order.sum(), 1)
        ranks["share_before"] = ranks["share"].reindex(order.index).cumsum().shift(fill_value=0)
    ranks["share"] = ranks["share"].fillna(0.0)
    ranks["share_before"] = ranks["share_before"].fillna(1.0)
    abc = np.where(ranks["share_before"] < cfg["abc"]["A"], "A",
                   np.where(ranks["share_before"] < cfg["abc"]["B"], "B", "C"))
    abc = np.where(ranks["revenue"] > 0, abc, "C")

    last = network.loc[:, network.columns >= since]
    mean = last.mean(axis=1)
    cv = (last.std(axis=1, ddof=0) / mean.replace(0, np.nan)).fillna(np.inf)
    xyz = np.where(cv < cfg["xyz"]["X"], "X", np.where(cv < cfg["xyz"]["Y"], "Y", "Z"))
    out = pd.DataFrame({"revenue_52w": ranks["revenue"], "revenue_share": ranks["share"], "abc": abc,
                        "cv": cv.replace(np.inf, np.nan), "xyz": xyz}, index=network.index)
    out["abc_xyz"] = out["abc"] + out["xyz"]
    return out
