import numpy as np
import pytest

from stock_kit.policy import cumulative, order_quantity, policy_levels, weeks_of_cover, z_value


def test_z_values():
    assert z_value(0.95) == pytest.approx(1.645, abs=1e-3)
    assert z_value(0.98) == pytest.approx(2.054, abs=1e-3)


def test_cumulative_handles_fractional_weeks():
    f = np.array([[10.0, 20.0, 30.0]])
    assert cumulative(f, np.array([1.5]))[0] == 20.0
    assert cumulative(f, np.array([9.0]))[0] == 60.0   # capped at the horizon


def test_weeks_of_cover():
    f = np.array([[10.0] * 10, [10.0] * 10, [0.0] * 10])
    assert list(weeks_of_cover(f, np.array([25.0, 0.0, 5.0]))) == [2.5, 0.0, 10.0]


def test_textbook_safety_stock_on_flat_demand():
    # d = 100/week, error 20% -> sigma 20, L = 3, R = 1, sd(L) = 1, z = 1.645
    f = np.full((1, 30), 100.0)
    lv = policy_levels(f, np.array([0.2]), np.array([3.0]), np.array([1.0]), np.array([1.645]), 1, 4)
    ss = 1.645 * np.sqrt(4 * 20 ** 2 + 100 ** 2 * 1 ** 2)
    assert lv["safety_stock"][0] == pytest.approx(ss)
    assert lv["reorder_point"][0] == pytest.approx(400 + ss)
    assert lv["order_up_to"][0] == pytest.approx(800 + ss)
    assert not lv["after_season"][0]


def test_no_order_when_the_season_ends_before_delivery():
    f = np.array([[100.0] * 4 + [5.0] * 20])
    lv = policy_levels(f, np.array([0.2]), np.array([4.0]), np.array([0.0]), np.array([1.645]), 1, 4)
    assert lv["after_season"][0]
    q = order_quantity(np.array([0.0]), lv["reorder_point"], lv["order_up_to"], np.array([1]), np.array([0]),
                       lv["after_season"])
    assert q["order_qty"][0] == 0


def test_order_rounds_up_to_case_and_moq():
    q = order_quantity(position=np.array([10.0, 10.0, 50.0]), reorder_point=np.array([40.0, 40.0, 40.0]),
                       order_up_to=np.array([75.0, 75.0, 75.0]), case_pack=np.array([12, 12, 12]),
                       moq=np.array([0, 100, 0]))
    assert list(q["need"]) == [65, 65, 0]
    assert list(q["order_qty"]) == [72, 108, 0]       # 6 cases; MOQ 100 -> 9 cases; above s -> none
    assert list(q["rounding_extra"]) == [7, 43, 0]
