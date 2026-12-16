import numpy as np
import pandas as pd

from stock_kit.allocate import location_plan, location_shares


def _forecast(rate):
    return pd.DataFrame([[rate] * 20], index=pd.Index(["A"], name="sku"))


def _stock(rows):
    return pd.DataFrame(rows, columns=["sku", "location", "on_hand", "on_order", "committed"])


def test_shares_come_from_recent_demand():
    by_loc = pd.DataFrame([[3, 3], [1, 1]], index=pd.MultiIndex.from_tuples([("A", "N"), ("A", "S")],
                                                                          names=["sku", "location"]))
    assert list(location_shares(by_loc, 2)) == [0.75, 0.25]


def test_transfer_from_full_to_empty_location_in_case_packs():
    stock = _stock([["A", "N", 120, 0, 0], ["A", "S", 0, 0, 0]])
    shares = pd.Series([0.5, 0.5], index=pd.MultiIndex.from_tuples([("A", "N"), ("A", "S")]))
    loc, tr = location_plan(stock, shares, _forecast(10.0), pd.Series({"A": 8}), high=8, low=2)
    assert len(tr) == 1
    t = tr.iloc[0]
    assert (t["from_location"], t["to_location"]) == ("N", "S")
    assert t["quantity"] == 56                       # target 60 = 12 weeks x 5/week, down to 7 cases
    assert loc["on_hand"].sum() == 120


def test_no_transfer_when_stock_is_balanced():
    stock = _stock([["A", "N", 30, 0, 0], ["A", "S", 30, 0, 0]])
    shares = pd.Series([0.5, 0.5], index=pd.MultiIndex.from_tuples([("A", "N"), ("A", "S")]))
    _, tr = location_plan(stock, shares, _forecast(10.0), pd.Series({"A": 1}), high=8, low=2)
    assert tr.empty


def test_unknown_locations_split_demand_equally():
    stock = _stock([["A", "X", 10, 0, 0], ["A", "Y", 10, 0, 0]])
    loc, _ = location_plan(stock, pd.Series(dtype=float), _forecast(10.0), pd.Series({"A": 1}), 8, 2)
    assert np.allclose(loc["share"], 0.5)
