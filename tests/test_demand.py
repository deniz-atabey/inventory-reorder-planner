import numpy as np
import pandas as pd

from stock_kit.demand import flag_unusual, last_full_week, week_of_year


def test_one_off_bulk_line_is_capped_at_the_quantile():
    lines = pd.DataFrame({"sku": ["A"] * 101, "quantity": [2] * 100 + [5000]})
    out = flag_unusual(lines, multiple=10, quantile=0.99)
    assert out["unusual"].sum() == 1
    cap = lines["quantity"].quantile(0.99)
    assert out["demand_qty"].iloc[-1] == cap
    assert out["demand_qty"].iloc[:100].eq(2).all()


def test_returns_do_not_count_as_demand():
    lines = pd.DataFrame({"sku": ["A", "A"], "quantity": [3, -2]})
    out = flag_unusual(lines, 10, 0.99)
    assert list(out["demand_qty"]) == [3, 0]


def test_half_week_at_the_end_is_left_out():
    days = pd.bdate_range("2024-01-01", "2024-01-26").append(pd.DatetimeIndex(["2024-01-29", "2024-01-30"]))
    decision, partial = last_full_week(pd.DataFrame({"date": days}))
    assert partial and decision == pd.Timestamp("2024-01-29")


def test_full_last_week_plans_the_next_monday():
    days = pd.bdate_range("2024-01-01", "2024-01-26")
    decision, partial = last_full_week(pd.DataFrame({"date": days}))
    assert not partial and decision == pd.Timestamp("2024-01-29")


def test_week_53_folds_into_52():
    weeks = pd.DatetimeIndex(["2020-12-28", "2021-01-04"])  # ISO week 53, week 1
    assert list(week_of_year(weeks)) == [51, 0]
