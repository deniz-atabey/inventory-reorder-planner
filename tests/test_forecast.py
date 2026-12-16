import numpy as np
import pandas as pd

from stock_kit.demand import week_of_year
from stock_kit.forecast import METHODS, prepare, select_and_forecast


def _prepared(y):
    weeks = pd.date_range("2022-01-03", periods=y.shape[1] + 52, freq="W-MON")
    return prepare(y, week_of_year(weeks))


def test_flat_demand_is_forecast_flat():
    y = np.full((3, 104), 50.0)
    sel = select_and_forecast(_prepared(y), 104, 26)
    assert np.allclose(sel.forecast, 50.0, rtol=0.05)
    assert ((sel.method >= 0) & (sel.method < len(METHODS))).all()


def test_seasonal_peak_is_carried_into_next_year():
    t = np.arange(104)
    peak = ((t % 52) >= 36) & ((t % 52) < 48)
    y = np.where(peak, 300.0, 100.0)[None, :].repeat(4, axis=0)
    sel = select_and_forecast(_prepared(y), 92, 12)   # plan at the start of the 2nd peak
    assert sel.forecast[:, :8].mean() > 2 * 100


def test_every_product_gets_a_forecast_even_with_short_history():
    y = np.zeros((2, 104))
    y[0, -10:] = 20.0                                  # 10 weeks of sales only
    sel = select_and_forecast(_prepared(y), 104, 26)
    assert np.isfinite(sel.forecast).all() and sel.forecast[0].mean() > 0
