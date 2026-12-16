"""Command line: plan a folder of files and write the Excel workbook.

    python -m stock_kit run                      # the demo store
    python -m stock_kit run path/to/folder       # your sales, stock and product card files
    python -m stock_kit run folder -o plan.xlsx --no-simulation
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from stock_kit.engine import load_demo, load_folder, run
from stock_kit.report import build_excel


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="python -m stock_kit", description="Inventory reorder planner")
    sub = ap.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run", help="plan a folder of files (or the demo store) and write an Excel workbook")
    r.add_argument("folder", nargs="?", help="folder with the sales history, stock levels and product card")
    r.add_argument("-o", "--output", help="Excel file to write (default: reorder_plan_<date>.xlsx)")
    r.add_argument("--no-simulation", action="store_true", help="skip the 26-week policy test (faster)")
    args = ap.parse_args(argv)

    inputs = load_folder(args.folder) if args.folder else load_demo()
    result = run(inputs, run_simulation=not args.no_simulation)
    s, cur = result.summary, result.settings["currency"]
    out = Path(args.output or f"reorder_plan_{result.decision:%Y-%m-%d}.xlsx")
    out.write_bytes(build_excel(result, args.folder or "Demo store"))

    print(f"Plan for the week of {result.decision:%d %b %Y}: {s['products']} products, {s['weeks']} weeks of sales")
    if result.has_stock:
        print(f"  Order this week:    {cur}{s['order_value']:,.0f} in {s['order_lines']} lines "
              f"from {s['suppliers_to_order']} suppliers")
        print(f"  At risk of running out: {s['stockout_risk']} products ({s['stockout_risk_a']} A items)")
        print(f"  Capital tied up:    {cur}{s['excess_value'] + s['dead_stock_value']:,.0f}")
        print(f"  Transfers:          {s['transfers']}")
    print(f"  Forecast error:     {s['wape']:.0%} WAPE")
    for name, ok, detail in result.checks:
        print(f"  [{'ok' if ok else 'CHECK'}] {name}: {detail}")
    print(f"Written: {out}")
    return 0 if all(ok for _, ok, _ in result.checks) else 1


if __name__ == "__main__":
    sys.exit(main())
