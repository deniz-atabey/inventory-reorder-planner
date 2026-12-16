"""Standard tables, column aliases and settings: the single source of truth.

Three inputs, whatever their source:

- sales: one row per sale line (or per day): date, sku, quantity; optional
  order_id, location, unit_price (or revenue). Negative quantities are returns.
- stock: one row per product and location: sku, on_hand; optional location,
  on_order, committed (sold but not shipped), next_arrival.
- card: one row per product: sku; optional product_name, category, supplier,
  lead_time_weeks (or lead_time_days), lead_time_sd_weeks, unit_cost,
  unit_price, case_pack, moq.
"""

from __future__ import annotations

import copy
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SETTINGS_FILE = ROOT / "configs" / "default_settings.yaml"
DEFAULT_LOCATION = "All"

SALES_COLUMNS: dict[str, list[str]] = {
    "date": ["date", "order_date", "invoice_date", "InvoiceDate", "Created at", "created_at", "Day",
             "Paid at", "sale_date", "transaction_date", "Date"],
    "sku": ["sku", "StockCode", "stock_code", "Lineitem sku", "Product variant SKU", "variant_sku",
            "product_sku", "item_code", "product_code", "item_id", "article"],
    "quantity": ["quantity", "qty", "Lineitem quantity", "Net quantity", "net_items_sold", "units",
                 "units_sold", "Quantity sold", "Ordered quantity"],
    "order_id": ["order_id", "Invoice", "invoice_no", "Name", "order_number", "order", "receipt"],
    "location": ["location", "warehouse", "store", "branch", "POS location name", "Location name"],
    "unit_price": ["unit_price", "Price", "Lineitem price", "selling_price", "price"],
    "revenue": ["revenue", "net_sales", "Net sales", "total_sales", "line_total", "sales", "amount"],
}
SALES_REQUIRED = ("date", "sku", "quantity")

STOCK_COLUMNS: dict[str, list[str]] = {
    "sku": ["sku", "SKU", "StockCode", "Variant SKU", "item_code", "product_code", "article"],
    "on_hand": ["on_hand", "On hand", "onhand", "stock_on_hand", "qty_on_hand", "quantity_on_hand",
                "Available", "available", "stock", "inventory", "Inventory quantity"],
    "location": ["location", "Location", "warehouse", "store", "branch"],
    "on_order": ["on_order", "Incoming", "incoming", "in_transit", "on_order_qty", "open_po"],
    "committed": ["committed", "Committed", "reserved", "allocated"],
    "next_arrival": ["next_arrival", "expected_arrival", "eta", "arrival_date"],
}
STOCK_REQUIRED = ("sku", "on_hand")

CARD_COLUMNS: dict[str, list[str]] = {
    "sku": ["sku", "SKU", "StockCode", "Variant SKU", "item_code", "product_code", "article"],
    "product_name": ["product_name", "Description", "Title", "title", "name", "product", "item_name"],
    "category": ["category", "Product type", "Type", "department", "product_category"],
    "supplier": ["supplier", "Vendor", "vendor", "manufacturer"],
    "lead_time_weeks": ["lead_time_weeks", "lead_time", "leadtime", "lead_time_wks"],
    "lead_time_days": ["lead_time_days", "leadtime_days"],
    "lead_time_sd_weeks": ["lead_time_sd_weeks", "lead_time_std", "lead_time_sd"],
    "unit_cost": ["unit_cost", "cost", "Cost per item", "cost_price", "purchase_price"],
    "unit_price": ["unit_price", "price", "Price", "selling_price", "retail_price"],
    "case_pack": ["case_pack", "pack_size", "case_qty", "units_per_case", "inner_pack"],
    "moq": ["moq", "min_order_qty", "minimum_order_quantity", "min_order"],
}
CARD_REQUIRED = ("sku",)
CARD_SIGNALS = ("supplier", "lead_time_weeks", "lead_time_days", "unit_cost", "case_pack", "moq")


def load_settings(path: Path | str | None = None) -> dict:
    """The default settings (a fresh copy, safe to change)."""
    with open(path or SETTINGS_FILE, encoding="utf-8") as fh:
        return copy.deepcopy(yaml.safe_load(fh))
