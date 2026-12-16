"""Stock policy and the order suggestion (periodic review, weekly).

For each product, with forecast weekly demand f, lead time L and its spread
sL (weeks), review period R and order cycle C:

    demand over L+R       D(L+R) = sum of the forecast over the next L+R weeks
    safety stock          SS     = z * sqrt((L+R) * sigma^2 + d^2 * sL^2),  sigma = e * d
    reorder point         s      = D(L+R) + SS
    order-up-to level     S      = s + forecast over the C weeks after that
    order (if position<s) q      = S - position, rounded up to the case pack, at least the MOQ

One exception: when the forecast after the delivery would arrive is under a
quarter of the rate before it (a season ending during the lead time), no order
is placed; the delivery would only land as next year's stock.

d is the average forecast over L+R and e the weekly forecast error as a share
of demand, measured in the backtest; so the buffer is large in the season and
small after it. z comes from the service level of the product's ABC class. Using the
forecast (not a flat average) is what makes the policy order more before a
season and less after it.
"""

from __future__ import annotations

from statistics import NormalDist

import numpy as np

AFTER_SEASON_SHARE = 0.25


def z_value(service_level: float) -> float:
    return NormalDist().inv_cdf(min(max(service_level, 0.5), 0.9999))


def cumulative(forecast: np.ndarray, weeks: np.ndarray) -> np.ndarray:
    """Forecast demand over the next ``weeks`` (fractional) for each product."""
    n, h = forecast.shape
    cum = np.concatenate([np.zeros((n, 1)), np.cumsum(forecast, axis=1)], axis=1)
    w = np.clip(np.asarray(weeks, dtype=float), 0, h)
    lo = np.floor(w).astype(int)
    hi = np.minimum(lo + 1, h)
    frac = w - lo
    rows = np.arange(n)
    return cum[rows, lo] + frac * (cum[rows, hi] - cum[rows, lo])


def weeks_of_cover(forecast: np.ndarray, stock: np.ndarray) -> np.ndarray:
    """How many weeks the stock lasts against the forecast (capped at the horizon)."""
    n, h = forecast.shape
    cum = np.cumsum(forecast, axis=1)
    stock = np.asarray(stock, dtype=float)
    out = np.full(n, float(h))
    for i in range(n):
        if stock[i] <= 0:
            out[i] = 0.0
            continue
        k = np.searchsorted(cum[i], stock[i], side="right")
        if k < h:
            before = cum[i, k - 1] if k else 0.0
            week = forecast[i, k]
            out[i] = k + ((stock[i] - before) / week if week > 0 else 0.0)
    return out


def policy_levels(forecast: np.ndarray, rel_sigma: np.ndarray, lead: np.ndarray, lead_sd: np.ndarray,
                  z: np.ndarray, review: float, cycle: float) -> dict[str, np.ndarray]:
    lr = lead + review
    d_lr = cumulative(forecast, lr)
    d_lead = cumulative(forecast, lead)
    avg = np.divide(d_lr, lr, out=np.zeros_like(d_lr), where=lr > 0)
    sigma = rel_sigma * avg
    ss = z * np.sqrt(lr * sigma ** 2 + avg ** 2 * lead_sd ** 2)
    s = d_lr + ss
    big_s = s + cumulative(forecast, lr + cycle) - d_lr
    rate_before = np.divide(d_lead, lead, out=np.zeros_like(d_lead), where=lead > 0)
    rate_after = (cumulative(forecast, lr + cycle) - d_lead) / (review + cycle)
    after_season = (rate_before > 0) & (rate_after < AFTER_SEASON_SHARE * rate_before)
    return {"demand_lead": d_lead, "demand_lead_review": d_lr, "sigma_ahead": sigma, "safety_stock": ss,
            "reorder_point": s, "order_up_to": big_s, "after_season": after_season}


def order_quantity(position: np.ndarray, reorder_point: np.ndarray, order_up_to: np.ndarray,
                   case_pack: np.ndarray, moq: np.ndarray, after_season: np.ndarray | None = None
                   ) -> dict[str, np.ndarray]:
    """Order when the position is below the reorder point; round up to the case pack and MOQ."""
    case = np.maximum(np.asarray(case_pack, dtype=float), 1)
    below = position < reorder_point
    if after_season is not None:
        below = below & ~after_season
    need = np.where(below, np.maximum(order_up_to - position, 0), 0.0)
    moq_cases = np.ceil(np.asarray(moq, dtype=float) / case) * case
    qty = np.where(need > 0, np.maximum(np.ceil(need / case) * case, moq_cases), 0.0)
    return {"need": need, "order_qty": qty, "rounding_extra": qty - need}
