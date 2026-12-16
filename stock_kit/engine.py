"""Run the whole plan: sales (+ stock, + product card) -> Result.

Steps: weekly demand -> ABC/XYZ -> forecast by backtest -> policy -> orders
-> locations and transfers -> findings -> policy simulation -> checks.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from stock_kit import allocate, classify, forecast, insights, policy, simulate
from stock_kit.demand import Demand, week_of_year, weekly_demand
from stock_kit.loaders import complete_card, load_card, load_sales, load_stock
from stock_kit.schema import ROOT, load_settings

DEMO = ROOT / "sample_data"


@dataclass
class Inputs:
    sales: pd.DataFrame
    stock: pd.DataFrame | None = None
    card: pd.DataFrame | None = None
    notes: list[str] = field(default_factory=list)


@dataclass
class Result:
    settings: dict
    decision: pd.Timestamp
    demand: Demand
    plan: pd.DataFrame            # one row per product
    forecast: pd.DataFrame        # sku x future weeks
    locations: pd.DataFrame       # one row per product and location
    transfers: pd.DataFrame
    purchase_orders: pd.DataFrame  # one row per product to order
    findings: pd.DataFrame
    cards: pd.DataFrame           # one row per rule, for the "this week" cards
    simulation: simulate.Simulation | None
    checks: list[tuple[str, bool, str]]
    notes: list[str]
    summary: dict
    has_stock: bool


def load_demo() -> Inputs:
    sales, n1 = load_sales(DEMO / "sales_history.csv.gz", "Sales history")
    stock, n2 = load_stock(DEMO / "stock_levels.csv", "Stock levels")
    card, n3 = load_card(DEMO / "product_card.csv", "Product card")
    return Inputs(sales, stock, card, n1 + n2 + n3)


def load_folder(folder: Path | str) -> Inputs:
    """Load every file in a folder by its kind (used by the command line)."""
    from stock_kit.detect import detect_kind
    found: dict[str, list] = {"sales": [], "stock": [], "card": []}
    notes: list[str] = []
    for path in sorted(Path(folder).iterdir()):
        if path.is_file():
            kind = detect_kind(str(path))
            if kind in found:
                found[kind].append(path)
    if not found["sales"]:
        raise SystemExit(f"No sales history file found in {folder}.")
    parts = []
    for p in found["sales"]:
        t, n = load_sales(str(p), p.name)
        parts.append(t)
        notes += n
    stock = card = None
    if found["stock"]:
        stock, n = load_stock(str(found["stock"][0]), found["stock"][0].name)
        notes += n
    if found["card"]:
        card, n = load_card(str(found["card"][0]), found["card"][0].name)
        notes += n
    return Inputs(pd.concat(parts, ignore_index=True), stock, card, notes)


def run(inputs: Inputs, settings: dict | None = None, run_simulation: bool = True) -> Result:
    st = settings or load_settings()
    pol, th = st["policy"], st["thresholds"]
    notes = list(inputs.notes)
    d = weekly_demand(inputs.sales, st)
    if d.partial_week_dropped:
        notes.append(f"The last week of sales ({d.decision:%d %b %Y} onwards) is incomplete and was left out; "
                     f"the plan is for the week of {d.decision:%d %b %Y}.")
    n_weeks = len(d.weeks)
    if n_weeks < 26:
        notes.append(f"Only {n_weeks} weeks of sales: forecasts follow the last few weeks and safety stock is wide. "
                     "The plan firms up with 6 months of history.")
    if n_weeks < forecast.OWN_PROFILE_WEEKS:
        notes.append(f"{n_weeks} weeks of sales: a season needs more than a year of history to measure, so forecasts "
                     "follow recent sales without a season.")
    unusual = d.lines[d.lines["unusual"]]
    if len(unusual):
        removed = (unusual["quantity"] - unusual["demand_qty"]).sum()
        share = removed / d.lines["quantity"].clip(lower=0).sum()
        notes.append(f"{len(unusual):,} one-off bulk sales were capped at each product's usual maximum: "
                     f"{removed:,.0f} units ({share:.0%} of units sold) are treated as unusual demand, not planned for.")

    # every product that sold or is in stock
    skus = d.network.index
    if inputs.stock is not None and not inputs.stock.empty:
        skus = skus.union(pd.Index(inputs.stock["sku"].unique()))
    network = d.network.reindex(skus, fill_value=0.0)
    card, card_notes = complete_card(inputs.card, skus, inputs.sales, st)
    notes += card_notes

    classes = classify.abc_xyz(d.weekly, network, d.decision, st)
    horizon = int(st["demand"]["forecast_horizon_weeks"])
    ext = pd.date_range(d.weeks[0], periods=len(d.weeks) + horizon, freq="W-MON")
    categories = card["category"] if card["category"].nunique() > 1 else None
    prep = forecast.prepare(network.to_numpy(), week_of_year(ext), categories)
    t = len(d.weeks)
    sel = forecast.select_and_forecast(prep, t, horizon, st["demand"]["backtest_weeks"])
    future = ext[t:]
    fc = pd.DataFrame(sel.forecast, index=skus, columns=future)

    # XYZ on demand with the season taken out, so a seasonal best-seller is not called erratic
    last52 = network.iloc[:, -52:].to_numpy()
    season = sel.profile[:, week_of_year(d.weeks[-52:])] if t >= 52 else np.ones_like(last52)
    deseason = last52 / np.maximum(season, 0.2)
    with np.errstate(divide="ignore", invalid="ignore"):
        cv = deseason.std(axis=1) / deseason.mean(axis=1)
    classes["cv"] = np.where(np.isfinite(cv), cv, np.nan)
    xcfg = st["classification"]["xyz"]
    classes["xyz"] = np.where(classes["cv"] < xcfg["X"], "X", np.where(classes["cv"] < xcfg["Y"], "Y", "Z"))
    classes["abc_xyz"] = classes["abc"] + classes["xyz"]

    service = classes["abc"].map(pol["service_level"]).astype(float)
    z = service.map(policy.z_value).to_numpy()
    lead = card["lead_time_weeks"].to_numpy(dtype=float)
    lv = policy.policy_levels(sel.forecast, sel.rel_sigma, lead, card["lead_time_sd_weeks"].to_numpy(dtype=float), z,
                              pol["review_weeks"], pol["order_cycle_weeks"])

    plan = pd.DataFrame(index=skus)
    plan.index.name = "sku"
    plan = plan.join(card[["product_name", "category", "supplier", "lead_time_weeks", "lead_time_sd_weeks",
                           "unit_cost", "unit_price", "case_pack", "moq"]])
    plan = plan.join(classes[["revenue_52w", "abc", "xyz", "abc_xyz", "cv"]])
    plan["service_level"] = service
    plan["method"] = [forecast.METHODS[i] for i in sel.method]
    plan["method_label"] = plan["method"].map(forecast.METHOD_LABELS)
    plan["wape"] = sel.wape[sel.method, np.arange(len(skus))]
    plan.loc[~np.isfinite(plan["wape"]), "wape"] = np.nan
    plan["bias"] = sel.bias
    plan["short_history"] = prep.first > t - forecast.OWN_PROFILE_WEEKS
    plan["sales_last_8w"] = network.iloc[:, -8:].sum(axis=1)
    plan["forecast_4w"] = sel.forecast[:, :4].sum(axis=1)
    plan["forecast_8w"] = sel.forecast[:, :8].sum(axis=1)
    plan["forecast_week"] = plan["forecast_4w"] / 4
    plan["sigma_week"] = sel.sigma
    for k, v in lv.items():
        plan[k] = v
    sold = network.to_numpy() > 0
    last_sale = np.where(sold.any(axis=1), t - 1 - np.argmax(sold[:, ::-1], axis=1), -1)
    plan["weeks_since_sale"] = np.where(last_sale >= 0, t - last_sale - 1, t)

    has_stock = inputs.stock is not None and not inputs.stock.empty
    checks: list[tuple[str, bool, str]] = []
    if has_stock:
        stock = inputs.stock.copy()
        net = stock.groupby("sku")[["on_hand", "on_order", "committed"]].sum().reindex(skus, fill_value=0.0)
        plan = plan.join(net)
        plan["available"] = (plan["on_hand"] - plan["committed"]).clip(lower=0)
        plan["position"] = plan["available"] + plan["on_order"]
        plan["cover_weeks"] = policy.weeks_of_cover(sel.forecast, plan["position"].to_numpy())
        oq = policy.order_quantity(plan["position"].to_numpy(), plan["reorder_point"].to_numpy(),
                                   plan["order_up_to"].to_numpy(), plan["case_pack"].to_numpy(),
                                   plan["moq"].to_numpy(), plan["after_season"].to_numpy())
        for k, v in oq.items():
            plan[k] = v
        plan["order_value"] = plan["order_qty"] * plan["unit_cost"]
        plan["arrival"] = d.decision + pd.to_timedelta(np.ceil(plan["lead_time_weeks"]) * 7, unit="D")
        plan["stockout_risk"] = (plan["position"] < plan["demand_lead"]) & (plan["forecast_4w"] > 0)
        plan["stock_value"] = plan["on_hand"] * plan["unit_cost"]
        plan["dead_stock"] = (plan["weeks_since_sale"] >= th["dead_stock_weeks"]) & (plan["on_hand"] > 0)
        keep = policy.cumulative(sel.forecast, np.full(len(skus), float(th["excess_cover_weeks"])))
        plan["excess_units"] = np.where(plan["dead_stock"], 0.0, np.maximum(plan["position"] - keep, 0))
        plan["excess_units"] = np.minimum(plan["excess_units"], plan["on_hand"])
        plan["excess_value"] = plan["excess_units"] * plan["unit_cost"]
        shares = allocate.location_shares(d.by_location, st["demand"]["location_share_weeks"])
        locations, transfers = allocate.location_plan(stock, shares, fc, plan["case_pack"],
                                                      th["transfer_high_cover_weeks"], th["transfer_low_cover_weeks"])
        checks.append(("Location stock adds up to the network total",
                       bool(np.isclose(locations["on_hand"].sum(), plan["on_hand"].sum())),
                       f"{locations['on_hand'].sum():,.0f} units in {locations['location'].nunique()} locations"))
    else:
        for c in ("on_hand", "on_order", "committed", "available", "position", "cover_weeks", "need", "order_qty",
                  "rounding_extra", "order_value", "stock_value", "excess_units", "excess_value"):
            plan[c] = np.nan
        plan["arrival"] = pd.NaT
        plan["stockout_risk"] = False
        plan["dead_stock"] = False
        locations = pd.DataFrame(columns=["sku", "location", "on_hand", "on_order", "committed", "share",
                                          "forecast_week", "cover_weeks"])
        transfers = pd.DataFrame(columns=["sku", "from_location", "to_location", "quantity", "from_cover_weeks",
                                          "to_cover_weeks"])
        notes.append("No stock file: the plan shows forecasts, safety stock and reorder points, but no order "
                     "quantities. Add a stock file to get this week's orders.")

    po = plan[plan["order_qty"] > 0].reset_index()
    po = po[["supplier", "sku", "product_name", "order_qty", "case_pack", "moq", "unit_cost", "order_value",
             "arrival", "on_hand", "on_order", "reorder_point", "order_up_to", "rounding_extra"]] \
        .sort_values(["supplier", "order_value"], ascending=[True, False]).reset_index(drop=True)
    findings = insights.find(plan, transfers, network, st)
    cards = insights.headline(findings)

    sim = None
    if run_simulation:
        sim = simulate.simulate(prep, d.weeks, skus, card.loc[skus], z, st)
        if sim is None:
            notes.append(f"The policy test replays past weeks and needs at least 38 weeks of sales "
                         f"({n_weeks} here); it is skipped.")

    checks.append(("Weekly demand adds up to the cleaned sales lines",
                   bool(np.isclose(d.network.to_numpy().sum(), d.lines["demand_qty"].sum())),
                   f"{d.lines['demand_qty'].sum():,.0f} units over {len(d.weeks)} weeks"))
    checks.append(("Every product has a forecast and a policy", len(fc) == len(plan) == len(skus),
                   f"{len(skus)} products"))
    if len(po):
        by_supplier = po.groupby("supplier")["order_value"].sum().sum()
        checks.append(("Purchase order lines add up to the supplier totals",
                       bool(np.isclose(by_supplier, po["order_value"].sum())),
                       f"{po['supplier'].nunique()} suppliers, {po['order_value'].sum():,.0f}"))

    summary = {
        "products": len(skus),
        "weeks": len(d.weeks),
        "decision": d.decision,
        "history_start": d.weeks[0],
        "stockout_risk": int(plan["stockout_risk"].sum()),
        "stockout_risk_a": int((plan["stockout_risk"] & (plan["abc"] == "A")).sum()),
        "order_lines": len(po),
        "order_value": float(po["order_value"].sum()) if len(po) else 0.0,
        "suppliers_to_order": int(po["supplier"].nunique()) if len(po) else 0,
        "stock_value": float(plan["stock_value"].sum()) if has_stock else np.nan,
        "excess_value": float(plan["excess_value"].sum()) if has_stock else np.nan,
        "dead_stock_value": float(plan.loc[plan["dead_stock"], "stock_value"].sum()) if has_stock else np.nan,
        "transfers": len(transfers),
        "median_cover": float(plan.loc[plan["forecast_4w"] > 0, "cover_weeks"].median()) if has_stock else np.nan,
        "wape": float((plan["wape"] * plan["sales_last_8w"]).sum() / plan.loc[plan["wape"].notna(), "sales_last_8w"].sum())
        if plan["wape"].notna().any() else np.nan,
    }
    return Result(st, d.decision, d, plan, fc, locations, transfers, po, findings, cards, sim, checks, notes,
                  summary, has_stock)
