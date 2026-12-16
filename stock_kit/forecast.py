"""Weekly demand forecasts: six simple methods, chosen per product by backtest.

Everything works on a products x weeks matrix, so a whole store is forecast
at once and the 26-week policy simulation can re-run the selection every week.

Season profile: two years of weekly data are too short for a weekly
Holt-Winters model (it needs two full years before the backtest). Instead the
seasonal pattern is measured from total demand of the product's category (or
the whole store), each week divided by its centred yearly average, averaged by
week of the year and smoothed. Products with more than 60 weeks of history
blend in their own pattern half and half.

Methods: four level estimates (4- and 8-week averages, slow and fast
exponential smoothing) computed on demand with the season taken out, then
multiplied by the season of the weeks ahead; a plain 8-week average for
products that do not follow the season; and "same weeks last year x growth".

Method choice: for each of the last 12 weeks, forecast the next 4 weeks'
total and compare with what sold; the method with the lowest WAPE wins. The
season profile used in the backtest is built only from data before it.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

METHODS = ("ma4", "ma8", "ses_0.2", "ses_0.4", "flat_ma8", "seasonal_naive")
METHOD_LABELS = {
    "ma4": "4-week average x season",
    "ma8": "8-week average x season",
    "ses_0.2": "Exponential smoothing (slow) x season",
    "ses_0.4": "Exponential smoothing (fast) x season",
    "flat_ma8": "8-week average, no season",
    "seasonal_naive": "Same weeks last year x growth",
}
SEASONAL = ("ma4", "ma8", "ses_0.2", "ses_0.4", "seasonal_naive")
OWN_PROFILE_WEEKS = 60
HORIZON_BACKTEST = 4


def _moving_average(x: np.ndarray, k: int) -> np.ndarray:
    """Centred moving average along the last axis; windows are cut at the edges."""
    length = x.shape[-1]
    k = max(1, min(k, length if length % 2 else length - 1))
    ones = np.ones(k)
    valid = np.convolve(np.ones(length), ones, mode="same")
    flat = x.reshape(-1, length)
    out = np.vstack([np.convolve(row, ones, mode="same") for row in flat]) / valid
    return out.reshape(x.shape)


def _profile(x: np.ndarray, woy: np.ndarray) -> np.ndarray:
    """(m, T) demand -> (m, 52) seasonal factors with mean 1."""
    base = _moving_average(x, 53)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(base > 0, x / base, np.nan)
    prof = np.full((x.shape[0], 52), np.nan)
    for w in range(52):
        cols = ratio[:, woy == w]
        if cols.shape[1]:
            with np.errstate(all="ignore"):
                prof[:, w] = np.nanmean(cols, axis=1) if np.isfinite(cols).any() else np.nan
    prof = np.where(np.isfinite(prof), prof, 1.0)
    prof = 0.25 * np.roll(prof, 1, axis=1) + 0.5 * prof + 0.25 * np.roll(prof, -1, axis=1)
    prof = prof / prof.mean(axis=1, keepdims=True)
    return np.clip(prof, 0.05, None)


def season_profile(y: np.ndarray, woy: np.ndarray, upto: int, first: np.ndarray,
                   groups: np.ndarray | None = None, own_weight: float = 0.5,
                   min_group: int = 3) -> np.ndarray:
    """(n, 52) factors from weeks before ``upto``.

    Base profile: the product's category when the category has at least ``min_group``
    products and 60 weeks of history (so a Christmas item follows Christmas, not the
    store), otherwise the whole store. Products with 60 weeks of their own history
    blend in their own profile half and half. With less than 60 weeks of history
    there is no full season to measure (only trend and noise), so every factor is 1.
    """
    if upto < OWN_PROFILE_WEEKS:
        return np.ones((y.shape[0], 52))
    hist = y[:, :upto]
    store = _profile(hist.sum(axis=0, keepdims=True), woy[:upto])[0]
    out = np.tile(store, (y.shape[0], 1))
    if groups is not None:
        for g in np.unique(groups):
            members = groups == g
            if members.sum() >= min_group and first[members].min() <= upto - OWN_PROFILE_WEEKS:
                out[members] = _profile(hist[members].sum(axis=0, keepdims=True), woy[:upto])[0]
    own = first <= upto - OWN_PROFILE_WEEKS
    if own.any():
        smooth = _moving_average(hist[own], 3)
        out[own] = own_weight * _profile(smooth, woy[:upto]) + (1 - own_weight) * out[own]
    return out


@dataclass
class Prepared:
    """Things computed once per demand matrix and reused at every forecast origin."""
    y: np.ndarray
    woy: np.ndarray          # week of year for history + future weeks
    first: np.ndarray        # index of each product's first sale (T if never)
    smooth3: np.ndarray
    groups: np.ndarray | None  # category code per product (None: whole store)


def prepare(y: np.ndarray, woy_ext: np.ndarray, groups=None) -> Prepared:
    y = np.asarray(y, dtype=float)
    sold = y > 0
    first = np.where(sold.any(axis=1), sold.argmax(axis=1), y.shape[1])
    codes = None if groups is None else np.unique(np.asarray(groups, dtype=str), return_inverse=True)[1]
    return Prepared(y, woy_ext, first, _moving_average(y, 3), codes)


def _ses(x: np.ndarray, alpha: float) -> np.ndarray:
    """Final exponential-smoothing level of each row (started at the mean of its first 4 weeks)."""
    if x.shape[1] == 0:
        return np.zeros(x.shape[0])
    level = x[:, :4].mean(axis=1)
    for k in range(x.shape[1]):
        level = alpha * x[:, k] + (1 - alpha) * level
    return level


def forecast_at(p: Prepared, t: int, horizon: int, prof: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Forecasts made at the start of week t (seeing weeks < t): (methods, n, horizon), and eligibility (methods, n).

    The level methods (moving averages, exponential smoothing) work on demand with the
    season taken out (demand / season factor) and put the season of the weeks ahead
    back in, so a flat average never carries November's rate into January.
    """
    y = p.y
    n = y.shape[0]
    out = np.zeros((len(METHODS), n, horizon))
    ok = np.ones((len(METHODS), n), dtype=bool)
    lo = max(0, t - 52)
    season_past = np.maximum(prof[:, p.woy[lo:t]], 0.2)
    flat = y[:, lo:t] / season_past
    ahead = prof[:, p.woy[t:t + horizon]]
    levels = [flat[:, -4:].mean(axis=1) if flat.shape[1] else np.zeros(n),
              flat[:, -8:].mean(axis=1) if flat.shape[1] else np.zeros(n),
              _ses(flat, 0.2), _ses(flat, 0.4)]
    for i, level in enumerate(levels):
        out[i] = level[:, None] * ahead
    # plain 8-week average, no season: for products whose demand does not follow the store's season
    out[4] = (y[:, max(0, t - 8):t].mean(axis=1) if t else np.zeros(n))[:, None]
    # same weeks last year (smoothed), scaled by this year's growth
    h = np.arange(horizon)
    lag = 52 * (1 + (h + 1) // 52)
    idx = t + h - lag
    if t >= OWN_PROFILE_WEEKS and (idx >= 0).all():
        last_year = p.smooth3[:, idx]
        with np.errstate(divide="ignore", invalid="ignore"):
            growth = y[:, t - 8:t].sum(axis=1) / y[:, t - 60:t - 52].sum(axis=1)
        growth = np.clip(np.where(np.isfinite(growth), growth, 1.0), 0.5, 2.0)
        out[5] = last_year * growth[:, None]
        ok[5] = p.first <= t - OWN_PROFILE_WEEKS
    else:
        ok[5] = False
    return out, ok


@dataclass
class Selection:
    method: np.ndarray       # (n,) index into METHODS
    wape: np.ndarray         # (methods, n) backtest WAPE (inf = not available)
    bias: np.ndarray         # (n,) of the chosen method: (forecast - actual) / actual
    sigma: np.ndarray        # (n,) weekly forecast error of the chosen method, in units (backtest weeks)
    rel_sigma: np.ndarray    # (n,) the same error as a share of weekly demand (scales with the season)
    forecast: np.ndarray     # (n, horizon) from week t on
    profile: np.ndarray      # (n, 52) season profile used for the forecast


def select_and_forecast(p: Prepared, t: int, horizon: int, backtest_weeks: int = 12) -> Selection:
    """Backtest every method over the weeks before t, pick the best per product, forecast from t."""
    y = p.y
    n = y.shape[0]
    m = len(METHODS)
    b = min(backtest_weeks, max(0, t - 8))
    origins = list(range(t - b, t - HORIZON_BACKTEST + 1)) if b >= HORIZON_BACKTEST else []
    abs_err = np.zeros((m, n))
    sq_err = np.zeros((m, n))
    signed = np.zeros((m, n))
    actual = np.zeros(n)
    usable = np.ones((m, n), dtype=bool)
    if origins:
        prof_bt = season_profile(y, p.woy, origins[0], p.first, p.groups)
        for o in origins:
            f, ok = forecast_at(p, o, HORIZON_BACKTEST, prof_bt)
            f4 = f.sum(axis=2)
            a4 = y[:, o:o + HORIZON_BACKTEST].sum(axis=1)
            abs_err += np.abs(f4 - a4)
            sq_err += (f4 - a4) ** 2
            signed += f4 - a4
            actual += a4
            usable &= ok
    with np.errstate(divide="ignore", invalid="ignore"):
        wape = np.where(usable & (actual > 0), abs_err / actual, np.inf)
    # simpler methods win ties: a tiny penalty in METHODS order
    choice = np.argmin(wape + np.arange(m)[:, None] * 1e-9, axis=0)
    choice = np.where(np.isfinite(wape.min(axis=0)), choice, METHODS.index("ma8"))
    rows = np.arange(n)
    k = max(len(origins), 1)
    sigma = np.sqrt(sq_err[choice, rows] / k) / np.sqrt(HORIZON_BACKTEST)
    mean_week = actual / (k * HORIZON_BACKTEST)
    if not origins:  # too little history: spread of weekly demand
        sigma = y[:, :t].std(axis=1) if t else np.zeros(n)
        mean_week = y[:, :t].mean(axis=1) if t else np.zeros(n)
    with np.errstate(divide="ignore", invalid="ignore"):
        rel_sigma = np.where(mean_week > 0, sigma / mean_week, 1.0)
    rel_sigma = np.clip(rel_sigma, 0.05, 3.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        bias = np.where(actual > 0, signed[choice, rows] / actual, 0.0)
    prof = season_profile(y, p.woy, t, p.first, p.groups) if t >= 8 else np.ones((n, 52))
    f, _ = forecast_at(p, t, horizon, prof)
    forecast = np.clip(f[choice, rows], 0, None)
    return Selection(choice, wape, bias, sigma, rel_sigma, forecast, prof)
