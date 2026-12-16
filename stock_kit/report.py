"""Excel workbook with the plan: one purchase order per supplier plus every table behind it.

Sheets: Summary, This week, Purchase orders, PO <supplier> (one each),
Product plan, Locations & transfers, Forecast, Policy test, Data check.
"""

from __future__ import annotations

import io
import re

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from stock_kit.engine import Result
from stock_kit.simulate import POLICY_LABELS

HEADER_FILL = PatternFill("solid", fgColor="257DE0")
HEADER_FONT = Font(bold=True, color="FFFFFF")
TITLE_FONT = Font(bold=True, size=14, color="191919")
BOLD = Font(bold=True, color="191919")
NOTE_FONT = Font(italic=True, color="666666")
INT_FMT = "#,##0"
DEC_FMT = "#,##0.0"
PCT_FMT = "0.0%"
DATE_FMT = "dd mmm yyyy"

LABELS = {
    "sku": "SKU", "product_name": "Product", "category": "Category", "supplier": "Supplier",
    "abc": "ABC", "xyz": "XYZ", "abc_xyz": "Class", "service_level": "Service level",
    "method_label": "Forecast method", "wape": "Backtest error (WAPE)", "bias": "Backtest bias",
    "short_history": "Short history", "sales_last_8w": "Sold, last 8 weeks", "forecast_4w": "Forecast, next 4 weeks",
    "forecast_8w": "Forecast, next 8 weeks", "on_hand": "On hand", "committed": "Committed", "on_order": "On order",
    "position": "Stock position", "cover_weeks": "Weeks of cover", "lead_time_weeks": "Lead time (weeks)",
    "safety_stock": "Safety stock", "reorder_point": "Reorder point", "order_up_to": "Order-up-to level",
    "need": "Units needed", "order_qty": "Order quantity", "rounding_extra": "Extra from case/MOQ",
    "case_pack": "Case pack", "moq": "Minimum order", "unit_cost": "Unit cost", "unit_price": "Unit price",
    "order_value": "Order value", "arrival": "Expected delivery", "stock_value": "Stock value",
    "excess_value": "Excess stock (value)", "weeks_since_sale": "Weeks since last sale",
    "stockout_risk": "Runs out before a delivery", "dead_stock": "Dead stock", "after_season": "Season ends before delivery",
    "severity": "Priority", "rule": "Rule", "finding": "What we found", "action": "What to do",
    "impact": "Money at stake", "impact_label": "Measured as", "location": "Location", "share": "Share of demand",
    "forecast_week": "Forecast per week", "from_location": "From", "to_location": "To", "quantity": "Units",
    "from_cover_weeks": "Weeks of stock (from)", "to_cover_weeks": "Weeks of stock (to)", "revenue_52w": "Revenue, 52 weeks",
    "line_value": "Line total", "week": "Week", "policy": "Policy", "demand": "Demand", "served": "Served",
    "lost": "Lost", "lost_value": "Lost sales", "stock_value_avg": "Stock value (end of week)",
    "fill_rate": "Demand served", "tied_up": "Capital tied up", "products": "Products",
}
MONEY = {"unit_cost", "unit_price", "order_value", "stock_value", "excess_value", "impact", "revenue_52w",
         "lost_value", "stock_value_avg", "line_value", "tied_up"}
INTS = {"on_hand", "committed", "on_order", "position", "safety_stock", "reorder_point", "order_up_to", "need",
        "order_qty", "rounding_extra", "case_pack", "moq", "sales_last_8w", "forecast_4w", "forecast_8w", "quantity",
        "weeks_since_sale", "demand", "served", "lost"}
DECS = {"cover_weeks", "lead_time_weeks", "forecast_week", "from_cover_weeks", "to_cover_weeks"}
PCTS = {"service_level", "wape", "bias", "share", "fill_rate"}

PLAN_COLS = ["sku", "product_name", "category", "supplier", "abc_xyz", "service_level", "method_label", "wape",
             "bias", "sales_last_8w", "forecast_4w", "forecast_8w", "on_hand", "committed", "on_order", "position",
             "cover_weeks", "lead_time_weeks", "safety_stock", "reorder_point", "order_up_to", "need", "order_qty",
             "rounding_extra", "case_pack", "moq", "unit_cost", "order_value", "arrival", "stock_value",
             "excess_value", "weeks_since_sale", "stockout_risk", "dead_stock", "after_season", "short_history"]


def _money_fmt(cur: str) -> str:
    cur = cur.replace('"', "")
    return f'"{cur}"#,##0.00;[Red]-"{cur}"#,##0.00'


def _write(ws: Worksheet, df: pd.DataFrame, row: int, cur: str, col: int = 1) -> int:
    for j, c in enumerate(df.columns):
        cell = ws.cell(row=row, column=col + j, value=LABELS.get(c, c))
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    money = _money_fmt(cur)
    for i, rec in enumerate(df.itertuples(index=False), start=row + 1):
        for j, (c, v) in enumerate(zip(df.columns, rec)):
            if v is pd.NA or v is pd.NaT or (isinstance(v, float) and np.isnan(v)):
                v = None
            elif isinstance(v, (np.bool_, bool)):
                v = "yes" if v else ""
            elif isinstance(v, pd.Timestamp):
                v = v.to_pydatetime()
            elif isinstance(v, np.generic):
                v = v.item()
            cell = ws.cell(row=i, column=col + j, value=v)
            if c in MONEY:
                cell.number_format = money
            elif c in INTS:
                cell.number_format = INT_FMT
            elif c in DECS:
                cell.number_format = DEC_FMT
            elif c in PCTS:
                cell.number_format = PCT_FMT
            elif c == "arrival" or (isinstance(c, pd.Timestamp)):
                cell.number_format = DATE_FMT if c == "arrival" else DEC_FMT
    return row + len(df) + 2


def _widths(ws: Worksheet, wide: dict[int, int] | None = None, default: int = 14) -> None:
    for j in range(1, ws.max_column + 1):
        ws.column_dimensions[get_column_letter(j)].width = (wide or {}).get(j, default)


def _sheet_name(prefix: str, name: str, used: set[str]) -> str:
    base = re.sub(r"[\[\]:*?/\\]", "", f"{prefix}{name}")[:31]
    out, k = base, 2
    while out in used:
        out = f"{base[:28]} {k}"
        k += 1
    used.add(out)
    return out


def build_excel(result: Result, source_label: str = "Demo store") -> bytes:
    r, st = result, result.settings
    cur = st["currency"]
    money = _money_fmt(cur)
    wb = Workbook()
    used: set[str] = set()

    # Summary ------------------------------------------------------------------------------------
    ws = wb.active
    ws.title = "Summary"
    used.add("Summary")
    ws["A1"] = "Inventory Reorder Plan"
    ws["A1"].font = TITLE_FONT
    s = r.summary
    ws["A2"] = (f"{source_label} - plan for the week of {r.decision:%d %b %Y}; sales history "
                f"{s['history_start']:%d %b %Y} to {r.decision - pd.Timedelta(days=1):%d %b %Y} ({s['weeks']} weeks).")
    ws["A2"].font = NOTE_FONT
    kpis = [("Products planned", s["products"], INT_FMT),
            ("Run out before a delivery could arrive", s["stockout_risk"], INT_FMT),
            ("... of which A items", s["stockout_risk_a"], INT_FMT),
            ("Order lines this week", s["order_lines"], INT_FMT),
            ("Order value this week", s["order_value"], money),
            ("Suppliers to order from", s["suppliers_to_order"], INT_FMT),
            ("Stock value (at cost)", s["stock_value"], money),
            (f"Stock beyond {st['thresholds']['excess_cover_weeks']:g} weeks of demand", s["excess_value"], money),
            (f"Dead stock (no sales for {st['thresholds']['dead_stock_weeks']:g}+ weeks)", s["dead_stock_value"], money),
            ("Transfers between locations", s["transfers"], INT_FMT),
            ("Median weeks of cover", s["median_cover"], DEC_FMT),
            ("Forecast error, last 12 weeks (WAPE)", s["wape"], PCT_FMT)]
    row = 4
    for label, value, fmt in kpis:
        ws.cell(row=row, column=1, value=label)
        c = ws.cell(row=row, column=2, value=None if value is None or (isinstance(value, float) and np.isnan(value))
                    else value)
        c.number_format = fmt
        row += 1
    if r.simulation is not None:
        row += 1
        sim = r.simulation
        ws.cell(row=row, column=1, value=f"Policy test: the last {len(sim.weekly['week'].unique())} weeks "
                                         f"({sim.start:%d %b} - {sim.end:%d %b %Y}) replayed against real demand").font = BOLD
        row += 1
        cols = ["fill_rate_all", "fill_rate_season", "lost_value_all", "lost_value_season", "avg_stock_value_all"]
        if len(sim.season_weeks) == 0:  # no peak-month weeks in the window: no separate peak columns
            cols = [c for c in cols if not c.endswith("_season")]
        t = sim.summary.loc[["rule_of_thumb", "flat_same_stock", "tool"], cols].reset_index()
        t["policy"] = t["policy"].map(POLICY_LABELS)
        names = {"policy": "Policy", "fill_rate_all": "Demand served", "fill_rate_season": f"Demand served, {sim.season_label}",
                 "lost_value_all": "Lost sales", "lost_value_season": f"Lost sales, {sim.season_label}",
                 "avg_stock_value_all": "Average stock value"}
        for j, c in enumerate(t.columns, start=1):
            h = ws.cell(row=row, column=j, value=names[c])
            h.fill, h.font = HEADER_FILL, HEADER_FONT
            h.alignment = Alignment(wrap_text=True)
        for i, rec in enumerate(t.itertuples(index=False), start=row + 1):
            for j, (c, v) in enumerate(zip(t.columns, rec), start=1):
                cell = ws.cell(row=i, column=j, value=v)
                cell.number_format = PCT_FMT if c.startswith("fill") else money if c != "policy" else "General"
        row += len(t) + 2
    ws.cell(row=row, column=1, value="Checks").font = BOLD
    row += 1
    for name, ok, detail in r.checks:
        ws.cell(row=row, column=1, value=("OK  " if ok else "CHECK  ") + name)
        ws.cell(row=row, column=2, value=detail)
        row += 1
    _widths(ws, {1: 46, 2: 22, 3: 18, 4: 16, 5: 18, 6: 18})

    # This week -----------------------------------------------------------------------------------
    ws = wb.create_sheet("This week")
    used.add("This week")
    f = r.findings.copy()
    if not f.empty:
        f["rule"] = f["rule"].str.replace("_", " ")
    _write(ws, f[["severity", "rule", "sku", "product_name", "finding", "action", "impact", "impact_label"]]
           if not f.empty else pd.DataFrame({"finding": ["Nothing to act on this week."]}), 1, cur)
    _widths(ws, {4: 32, 5: 70, 6: 60, 8: 18}, 12)
    ws.freeze_panes = "A2"

    # Purchase orders -----------------------------------------------------------------------------
    ws = wb.create_sheet("Purchase orders")
    used.add("Purchase orders")
    po = r.purchase_orders
    _write(ws, po[["supplier", "sku", "product_name", "order_qty", "case_pack", "moq", "unit_cost", "order_value",
                   "arrival"]], 1, cur)
    _widths(ws, {1: 22, 3: 34}, 13)
    ws.freeze_panes = "A2"
    for supplier, g in po.groupby("supplier"):
        ws = wb.create_sheet(_sheet_name("PO ", supplier, used))
        ws["A1"] = f"Purchase order draft - {supplier}"
        ws["A1"].font = TITLE_FONT
        ws["A2"] = f"Order date: {r.decision:%d %b %Y}    Expected delivery: {g['arrival'].min():%d %b %Y}"
        ws["A2"].font = NOTE_FONT
        lines = g[["sku", "product_name", "order_qty", "case_pack", "unit_cost", "order_value"]].copy()
        lines = lines.rename(columns={"order_value": "line_value"})
        nxt = _write(ws, lines, 4, cur)
        ws.cell(row=nxt - 1, column=5, value="Total").font = BOLD
        total = ws.cell(row=nxt - 1, column=6, value=f"=SUM(F5:F{nxt - 2})")
        total.number_format, total.font = money, BOLD
        _widths(ws, {2: 36}, 13)

    # Product plan --------------------------------------------------------------------------------
    ws = wb.create_sheet("Product plan")
    plan = r.plan.reset_index()
    _write(ws, plan[[c for c in PLAN_COLS if c in plan]], 1, cur)
    _widths(ws, {2: 32, 4: 20, 7: 30}, 12)
    ws.freeze_panes = "C2"

    # Locations ---------------------------------------------------------------------------------------
    ws = wb.create_sheet("Locations & transfers")
    if r.has_stock and len(r.locations):
        ws["A1"] = "Transfers suggested"
        ws["A1"].font = BOLD
        row = _write(ws, r.transfers if len(r.transfers) else pd.DataFrame({"sku": ["none"]}), 2, cur)
        ws.cell(row=row, column=1, value="Stock by location").font = BOLD
        loc = r.locations.merge(r.plan[["product_name"]], left_on="sku", right_index=True, how="left")
        _write(ws, loc[["sku", "product_name", "location", "on_hand", "on_order", "share", "forecast_week",
                        "cover_weeks"]], row + 1, cur)
    else:
        ws["A1"] = "No stock file: add stock levels by location to see transfers."
    _widths(ws, {2: 32}, 14)

    # Forecast ------------------------------------------------------------------------------------------
    ws = wb.create_sheet("Forecast")
    fc = r.forecast.iloc[:, :26].round(1)
    fc.columns = [c.strftime("%d %b %Y") for c in fc.columns]
    fc = fc.reset_index().rename(columns={"index": "sku"})
    fc.insert(1, "product_name", r.plan["product_name"].reindex(fc["sku"]).values)
    fc.insert(2, "method_label", r.plan["method_label"].reindex(fc["sku"]).values)
    _write(ws, fc, 1, cur)
    _widths(ws, {2: 32, 3: 30}, 11)
    ws.freeze_panes = "D2"

    # Policy test ---------------------------------------------------------------------------------------
    ws = wb.create_sheet("Policy test")
    if r.simulation is not None:
        w = r.simulation.weekly.copy()
        w["policy"] = w["policy"].map(POLICY_LABELS)
        w["fill_rate"] = w["served"] / w["demand"]
        w = w.rename(columns={"stock_value": "stock_value_avg"})
        _write(ws, w[["week", "policy", "demand", "served", "lost", "fill_rate", "lost_value", "stock_value_avg"]],
               1, cur)
        for row_cells in ws.iter_rows(min_row=2, max_col=1):
            row_cells[0].number_format = DATE_FMT
    else:
        ws["A1"] = "Not enough history for the policy test (needs about 40 weeks)."
    _widths(ws, {2: 40}, 14)

    # Data check ----------------------------------------------------------------------------------------
    ws = wb.create_sheet("Data check")
    ws["A1"] = "Notes on the data"
    ws["A1"].font = BOLD
    row = 2
    for n in r.notes or ["No issues found."]:
        ws.cell(row=row, column=1, value=n)
        row += 1
    row += 1
    ws.cell(row=row, column=1, value="Settings used").font = BOLD
    row += 1
    pol = st["policy"]
    for k, v in [("Service level A / B / C", " / ".join(f"{pol['service_level'][c]:.0%}" for c in "ABC")),
                 ("Review period (weeks)", pol["review_weeks"]), ("Order cycle (weeks)", pol["order_cycle_weeks"]),
                 ("Weeks of cover counted as excess", st["thresholds"]["excess_cover_weeks"]),
                 ("No sales for (weeks) = dead stock", st["thresholds"]["dead_stock_weeks"])]:
        ws.cell(row=row, column=1, value=k)
        ws.cell(row=row, column=2, value=v)
        row += 1
    _widths(ws, {1: 110, 2: 16})

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
