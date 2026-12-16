"""Stock by location: weeks of cover per location and transfers instead of orders.

Orders are planned for the whole network (suppliers deliver to one place);
each location's share of demand comes from its last 26 weeks. When one
location holds more than ``high`` weeks and another fewer than ``low``, stock
is moved: the receiver is filled to the network's average cover, without
taking the giver below it.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from stock_kit.policy import weeks_of_cover


def location_shares(by_location: pd.DataFrame, weeks: int) -> pd.Series:
    """(sku, location) -> share of the product's demand in the last ``weeks`` (equal split if no sales)."""
    recent = by_location.iloc[:, -weeks:].sum(axis=1)
    total = recent.groupby(level="sku").transform("sum")
    count = recent.groupby(level="sku").transform("size")
    return (recent / total.replace(0, np.nan)).fillna(1 / count)


def location_plan(stock: pd.DataFrame, shares: pd.Series, forecast: pd.DataFrame, case_pack: pd.Series,
                  high: float, low: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per (sku, location): stock, weekly forecast, cover; plus a transfer list."""
    idx = pd.MultiIndex.from_frame(stock[["sku", "location"]])
    loc = stock.set_index(["sku", "location"])[["on_hand", "on_order", "committed"]].copy()
    share = pd.Series(shares.reindex(idx).to_numpy(), index=loc.index)
    # a location with stock but no sales gets no share; if the sales file has no matching
    # locations at all for a product, its demand is split equally over its stock locations
    sku_level = loc.index.get_level_values("sku")
    none_known = share.isna().groupby(sku_level).transform("all").to_numpy()
    count = share.groupby(sku_level).transform("size").to_numpy()
    loc["share"] = np.where(none_known, 1 / count, share.fillna(0.0).to_numpy())
    f = forecast.reindex(loc.index.get_level_values("sku")).to_numpy() * loc["share"].to_numpy()[:, None]
    available = (loc["on_hand"] - loc["committed"]).clip(lower=0)
    loc["forecast_week"] = f[:, :4].mean(axis=1)
    loc["cover_weeks"] = weeks_of_cover(f, available.to_numpy())
    transfers = []
    for sku, g in loc.groupby(level="sku"):
        if len(g) < 2 or g["forecast_week"].sum() <= 0:
            continue
        g = g.droplevel("sku")
        avail = (g["on_hand"] - g["committed"]).clip(lower=0)
        target_cover = avail.sum() / g["forecast_week"].sum()
        givers = g[(g["cover_weeks"] > high)].index
        takers = g[(g["cover_weeks"] < low) & (g["forecast_week"] > 0)].index
        pack = float(case_pack.get(sku, 1) or 1)
        spare = {gv: avail[gv] - target_cover * g.loc[gv, "forecast_week"] for gv in givers}
        for tk in takers.sort_values():
            want = target_cover * g.loc[tk, "forecast_week"] - avail[tk]
            for gv in sorted(spare, key=lambda k: -spare[k]):
                qty = np.floor(min(want, spare[gv]) / pack) * pack
                if qty <= 0:
                    continue
                transfers.append({"sku": sku, "from_location": gv, "to_location": tk, "quantity": qty,
                                  "from_cover_weeks": g.loc[gv, "cover_weeks"],
                                  "to_cover_weeks": g.loc[tk, "cover_weeks"]})
                spare[gv] -= qty
                want -= qty
                if want <= 0:
                    break
    cols = ["sku", "from_location", "to_location", "quantity", "from_cover_weeks", "to_cover_weeks"]
    return loc.reset_index(), pd.DataFrame(transfers, columns=cols)
