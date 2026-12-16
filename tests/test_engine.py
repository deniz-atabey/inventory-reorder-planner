import json
from pathlib import Path

import pandas as pd

from stock_kit.engine import Inputs, run

KEY = json.loads((Path(__file__).parents[1] / "sample_data" / "answer_key" / "stories.json").read_text())


def _found(demo, rule):
    return set(demo.findings.loc[demo.findings["rule"] == rule, "sku"])


def test_all_checks_pass(demo):
    assert all(ok for _, ok, _ in demo.checks), demo.checks


def test_plan_is_for_the_monday_after_the_last_full_week(demo):
    assert demo.decision == pd.Timestamp(KEY["decision_date"])
    assert demo.summary["products"] == KEY["products"]


def test_every_planted_story_is_found(demo):
    s = KEY["stories"]
    assert set(s["stockout_risk"]["skus"]) <= _found(demo, "stockout_risk")
    assert set(s["excess_cover"]["skus"]) <= _found(demo, "excess_cover")
    assert set(s["moq_excess"]["skus"]) <= _found(demo, "moq_excess")
    assert set(s["dead_stock"]["skus"]) <= _found(demo, "dead_stock")
    assert set(s["transfer"]["skus"]) <= set(demo.transfers["sku"])


def test_transfers_go_from_north_to_south(demo):
    t = demo.transfers.set_index("sku").loc[KEY["stories"]["transfer"]["skus"]]
    assert (t["from_location"] == "North").all() and (t["to_location"] == "South").all()


def test_purchase_orders_respect_case_pack_and_moq(demo):
    po = demo.purchase_orders
    assert (po["order_qty"] % po["case_pack"] == 0).all()
    assert (po["order_qty"] >= po["moq"]).all()
    assert po["order_value"].sum() == demo.summary["order_value"]


def test_tool_beats_both_baselines_in_the_season(demo):
    sm = demo.simulation.summary
    assert sm.loc["tool", "fill_rate_season"] > sm.loc["flat_same_stock", "fill_rate_season"]
    assert sm.loc["tool", "fill_rate_season"] > sm.loc["rule_of_thumb", "fill_rate_season"]
    # the flat baseline holds the same average stock value (that is how it is built)
    assert abs(sm.loc["flat_same_stock", "avg_stock_value_all"] / sm.loc["tool", "avg_stock_value_all"] - 1) < 0.01


def test_sales_only_still_plans(demo):
    lines = demo.demand.lines[["date", "sku", "quantity", "unit_price", "location"]]
    r = run(Inputs(lines, None, None, []), run_simulation=False)
    assert not r.has_stock and r.purchase_orders.empty
    assert r.plan["reorder_point"].notna().all()
    assert any("No stock file" in n for n in r.notes)


def _subset(demo, n=25):
    """A small slice of the demo store: the first n products, every file."""
    from stock_kit.engine import load_demo
    full = load_demo()
    keep = set(full.card["sku"].head(n))
    return Inputs(full.sales[full.sales["sku"].isin(keep)], full.stock[full.stock["sku"].isin(keep)],
                  full.card[full.card["sku"].isin(keep)], [])


def test_short_history_plans_without_a_season(demo):
    inp = _subset(demo)
    inp.sales = inp.sales[inp.sales["date"] >= "2011-06-06"]  # about 26 weeks
    r = run(inp)
    assert all(ok for _, ok, _ in r.checks), r.checks
    assert any("season needs more than a year" in n for n in r.notes)
    assert r.simulation is None and any("policy test" in n for n in r.notes)
    assert r.plan["reorder_point"].notna().all()


def test_policy_test_without_peak_weeks_has_no_peak_figures(demo):
    from stock_kit import report
    from stock_kit.schema import load_settings
    st = load_settings()
    st["simulation"]["peak_months"] = [1, 2]  # the replayed window runs June to November
    r = run(_subset(demo), st)
    sim = r.simulation
    assert len(sim.season_weeks) == 0 and sim.season_start is None
    assert sim.summary["fill_rate_season"].isna().all()
    assert sim.summary["fill_rate_all"].between(0, 1).all()
    report.build_excel(r)  # the summary sheet drops the peak columns instead of failing
