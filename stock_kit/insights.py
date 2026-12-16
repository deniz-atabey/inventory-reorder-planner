"""From numbers to actions: the weekly stock questions as rules.

Each finding has the product, what was found (with numbers), what to do,
and the money at stake, so the list can be sorted by what matters most.
Thresholds come from ``configs/default_settings.yaml`` (``thresholds``).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from stock_kit.forecast import SEASONAL

RULES = {
    "stockout_risk": ("Order now: stock runs out before a delivery could arrive", "sales at risk"),
    "transfer": ("Move stock between locations instead of ordering", "sales it protects"),
    "season_shift": ("Demand is about to change with the season", "over-order avoided"),
    "moq_excess": ("The minimum order buys far more than needed", "extra stock bought"),
    "excess_cover": ("More than half a year of stock: stop ordering", "capital tied up"),
    "dead_stock": ("No sales for weeks while stock waits", "stock value"),
    "erratic_high_service": ("Erratic best-seller: high safety stock for a hard-to-forecast item", "safety stock value"),
    "forecast_bias": ("Forecast keeps missing in one direction: review this product", ""),
}
SEVERITY = {"stockout_risk": "high", "transfer": "high", "season_shift": "medium", "moq_excess": "medium",
            "excess_cover": "medium", "dead_stock": "medium", "erratic_high_service": "low", "forecast_bias": "low"}


def _money(x: float, cur: str) -> str:
    return f"{cur}{x:,.0f}"


def _units(x: float) -> str:
    return f"{x:,.0f}"


def find(plan: pd.DataFrame, transfers: pd.DataFrame, history: pd.DataFrame, settings: dict) -> pd.DataFrame:
    th, cur = settings["thresholds"], settings["currency"]
    rows: list[dict] = []
    has_stock = plan["on_hand"].notna().any()

    def add(rule, r, finding, action, impact):
        rows.append({"rule": rule, "severity": SEVERITY[rule], "sku": r.name, "product_name": r["product_name"],
                     "abc_xyz": r["abc_xyz"], "finding": finding, "action": action, "impact": float(max(impact, 0.0)),
                     "impact_label": RULES[rule][1]})

    last8 = history.iloc[:, -8:].mean(axis=1)
    for sku, r in plan.iterrows():
        if has_stock and r["stockout_risk"]:
            short = r["demand_lead"] - r["position"]
            add("stockout_risk", r,
                f"Stock covers {r['cover_weeks']:.1f} weeks; a new delivery takes {r['lead_time_weeks']:.0f} weeks. "
                f"About {_units(short)} units of demand would find no stock.",
                f"Order {_units(r['order_qty'])} units from {r['supplier']} this week"
                + (", and ask for faster delivery or move stock from another location." if r["abc"] == "A" else "."),
                short * r["unit_price"])
        if has_stock and r["dead_stock"]:
            add("dead_stock", r,
                f"No sales for {r['weeks_since_sale']:.0f} weeks; {_units(r['on_hand'])} units "
                f"({_money(r['stock_value'], cur)}) in stock.",
                "Clear it: discount, bundle with a best-seller, or return to the supplier.",
                r["stock_value"])
        elif has_stock and r["cover_weeks"] > th["excess_cover_weeks"] and r["excess_value"] > 0:
            add("excess_cover", r,
                f"Stock lasts {r['cover_weeks']:.0f} weeks at the forecast rate; "
                f"{_money(r['excess_value'], cur)} is beyond {th['excess_cover_weeks']} weeks.",
                "Stop reordering; run a promotion or return the surplus.",
                r["excess_value"])
        if has_stock and r["order_qty"] > 0 and r["need"] > 0 \
                and r["rounding_extra"] > th["moq_excess_share"] * r["need"]:
            add("moq_excess", r,
                f"Needs {_units(r['need'])} units, but the minimum order is {_units(r['moq'])}: "
                f"{_units(r['rounding_extra'])} extra units ({_money(r['rounding_extra'] * r['unit_cost'], cur)}).",
                f"Ask {r['supplier']} for a smaller minimum, or combine it with other products in one order.",
                r["rounding_extra"] * r["unit_cost"])
        recent = last8.get(sku, 0.0)
        ahead = r["forecast_8w"] / 8
        if recent > 0 and r["method"] in SEASONAL and r["abc"] in ("A", "B") \
                and abs(ahead / recent - 1) > th["season_change_share"]:
            change = ahead / recent - 1
            naive_4w = recent * 4
            gap = abs(naive_4w - r["forecast_4w"])
            add("season_shift", r,
                f"The next 8 weeks are forecast {change:+.0%} against the last 8 weeks "
                f"({ahead:,.0f} vs {recent:,.0f} units a week).",
                ("Order less than recent sales suggest; the season is ending." if change < 0
                 else "Bring the season order forward."),
                gap * r["unit_cost"])
        if r["abc"] == "A" and r["xyz"] == "Z" and np.isfinite(r["safety_stock"]):
            add("erratic_high_service", r,
                f"Weekly demand varies by {r['cv']:.1f}x its average; at {r['service_level']:.0%} service the "
                f"safety stock is {_units(r['safety_stock'])} units.",
                "Check whether large orders can be made to order or booked ahead; then hold less.",
                r["safety_stock"] * r["unit_cost"])
        if abs(r["bias"]) > th["forecast_bias_share"] and r["forecast_4w"] > 0 and r["abc"] in ("A", "B"):
            add("forecast_bias", r,
                f"In the backtest the forecast was {r['bias']:+.0%} off on average, always in the same direction.",
                "Demand may have changed (new listing, lost customer): review this product by hand.", 0.0)

    for _, t in transfers.iterrows():
        r = plan.loc[t["sku"]]
        add("transfer", r,
            f"{t['from_location']} has {t['from_cover_weeks']:.0f} weeks of stock, "
            f"{t['to_location']} has {t['to_cover_weeks']:.1f}.",
            f"Move {_units(t['quantity'])} units from {t['from_location']} to {t['to_location']}"
            + (" instead of ordering more." if r["order_qty"] == 0 else "."),
            t["quantity"] * r["unit_price"])

    cols = ["rule", "severity", "sku", "product_name", "abc_xyz", "finding", "action", "impact", "impact_label"]
    out = pd.DataFrame(rows, columns=cols)
    order = {k: i for i, k in enumerate(RULES)}
    return out.sort_values(["rule", "impact"], key=lambda s: s.map(order) if s.name == "rule" else -s,
                           kind="stable").reset_index(drop=True)


def headline(findings: pd.DataFrame) -> pd.DataFrame:
    """One card per rule: count, total money, the three biggest products."""
    if findings.empty:
        return pd.DataFrame(columns=["rule", "title", "severity", "count", "impact", "impact_label", "examples"])
    out = []
    for rule, g in findings.groupby("rule", sort=False):
        g = g.sort_values("impact", ascending=False)
        out.append({"rule": rule, "title": RULES[rule][0], "severity": SEVERITY[rule], "count": len(g),
                    "impact": g["impact"].sum(), "impact_label": RULES[rule][1],
                    "examples": g.head(3)[["sku", "product_name", "action"]].to_dict("records")})
    sev = {"high": 0, "medium": 1, "low": 2}
    return (pd.DataFrame(out).assign(_s=lambda d: d["severity"].map(sev))
            .sort_values(["_s", "impact"], ascending=[True, False]).drop(columns="_s").reset_index(drop=True))
