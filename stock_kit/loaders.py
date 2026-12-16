"""Turn any sales, stock or product-card file into the standard tables in ``schema``.

Each loader returns (table, notes): notes are plain sentences about rows left
out or values filled in, shown in the app's data check.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from stock_kit.readers import ReaderError, Source, clean_text, find_columns, parse_amounts, parse_dates, read_table
from stock_kit.schema import (CARD_COLUMNS, CARD_REQUIRED, DEFAULT_LOCATION, SALES_COLUMNS, SALES_REQUIRED,
                              STOCK_COLUMNS, STOCK_REQUIRED)


def _frame(source: Source | pd.DataFrame) -> pd.DataFrame:
    if isinstance(source, pd.DataFrame):
        return source.astype("string")
    return read_table(source)


def _sku(s: pd.Series) -> pd.Series:
    return clean_text(s).str.upper()


def load_sales(source: Source | pd.DataFrame, label: str = "Sales file") -> tuple[pd.DataFrame, list[str]]:
    df = _frame(source)
    cols = find_columns(df, SALES_COLUMNS, SALES_REQUIRED, label)
    out = pd.DataFrame({
        "date": parse_dates(df[cols["date"]]).dt.normalize(),
        "sku": _sku(df[cols["sku"]]),
        "quantity": parse_amounts(df[cols["quantity"]]),
    })
    out["order_id"] = clean_text(df[cols["order_id"]]) if cols["order_id"] else pd.NA
    out["location"] = clean_text(df[cols["location"]]).fillna(DEFAULT_LOCATION) if cols["location"] else DEFAULT_LOCATION
    price = parse_amounts(df[cols["unit_price"]]) if cols["unit_price"] else pd.Series(np.nan, index=df.index)
    if cols["revenue"] and price.isna().all():
        price = parse_amounts(df[cols["revenue"]]) / out["quantity"].replace(0, np.nan)
    out["unit_price"] = price.abs()
    notes = []
    bad = out[["date", "sku", "quantity"]].isna().any(axis=1)
    if bad.any():
        notes.append(f"{label}: {bad.sum():,} rows without a readable date, SKU or quantity were left out.")
    out = out[~bad & (out["quantity"] != 0)].reset_index(drop=True)
    if out.empty:
        raise ReaderError(f"{label}: no sales rows could be read.")
    out["location"] = out["location"].astype(str)
    return out, notes


def load_stock(source: Source | pd.DataFrame, label: str = "Stock file") -> tuple[pd.DataFrame, list[str]]:
    df = _frame(source)
    cols = find_columns(df, STOCK_COLUMNS, STOCK_REQUIRED, label)
    out = pd.DataFrame({"sku": _sku(df[cols["sku"]]),
                        "on_hand": parse_amounts(df[cols["on_hand"]]).fillna(0)})
    out["location"] = clean_text(df[cols["location"]]).fillna(DEFAULT_LOCATION) if cols["location"] else DEFAULT_LOCATION
    for c in ("on_order", "committed"):
        out[c] = parse_amounts(df[cols[c]]).fillna(0) if cols[c] else 0.0
    out["next_arrival"] = parse_dates(df[cols["next_arrival"]]) if cols["next_arrival"] else pd.NaT
    notes = []
    if out["sku"].isna().any():
        notes.append(f"{label}: {out['sku'].isna().sum():,} rows without a SKU were left out.")
    out = out[out["sku"].notna()]
    out["location"] = out["location"].astype(str)
    neg = out["on_hand"] < 0
    if neg.any():
        notes.append(f"{label}: {neg.sum():,} negative stock values were counted as zero.")
        out.loc[neg, "on_hand"] = 0
    out = (out.groupby(["sku", "location"], as_index=False)
           .agg(on_hand=("on_hand", "sum"), on_order=("on_order", "sum"), committed=("committed", "sum"),
                next_arrival=("next_arrival", "min")))
    return out, notes


def load_card(source: Source | pd.DataFrame, label: str = "Product card") -> tuple[pd.DataFrame, list[str]]:
    df = _frame(source)
    cols = find_columns(df, CARD_COLUMNS, CARD_REQUIRED, label)
    out = pd.DataFrame({"sku": _sku(df[cols["sku"]])})
    for c in ("product_name", "category", "supplier"):
        out[c] = clean_text(df[cols[c]]) if cols[c] else pd.NA
    for c in ("lead_time_weeks", "lead_time_sd_weeks", "unit_cost", "unit_price", "case_pack", "moq"):
        out[c] = parse_amounts(df[cols[c]]) if cols[c] else np.nan
    if cols["lead_time_days"]:
        out["lead_time_weeks"] = out["lead_time_weeks"].fillna(parse_amounts(df[cols["lead_time_days"]]) / 7)
    out = out[out["sku"].notna()].drop_duplicates("sku", keep="first").reset_index(drop=True)
    return out, []


def complete_card(card: pd.DataFrame | None, skus: pd.Index, sales: pd.DataFrame,
                  settings: dict) -> tuple[pd.DataFrame, list[str]]:
    """One card row per sold SKU; missing values filled with defaults, and every default said out loud."""
    pol = settings["policy"]
    base = pd.DataFrame(index=pd.Index(skus, name="sku"))
    if card is not None and not card.empty:
        base = base.join(card.set_index("sku"), how="left")
    for c in ("product_name", "category", "supplier"):
        if c not in base:
            base[c] = pd.NA
    for c in ("lead_time_weeks", "lead_time_sd_weeks", "unit_cost", "unit_price", "case_pack", "moq"):
        if c not in base:
            base[c] = np.nan
    notes: list[str] = []
    missing_card = base["supplier"].isna() & base["lead_time_weeks"].isna() & base["unit_cost"].isna()
    if missing_card.all():
        notes.append("No product card: lead time "
                     f"{pol['default_lead_time_weeks']} weeks, case pack 1, no minimum order and "
                     f"unit cost = {pol['default_cost_ratio']:.0%} of the selling price are assumed.")
    elif missing_card.any():
        notes.append(f"{missing_card.sum()} sold products are not on the product card; defaults are used for them.")

    sold_price = (sales[sales["quantity"] > 0].groupby("sku")["unit_price"].median())
    base["unit_price"] = base["unit_price"].fillna(sold_price.reindex(base.index))
    no_cost = base["unit_cost"].isna()
    if no_cost.any() and not missing_card.all():
        notes.append(f"{no_cost.sum()} products have no unit cost: "
                     f"{pol['default_cost_ratio']:.0%} of the selling price is used.")
    base["unit_cost"] = base["unit_cost"].fillna(base["unit_price"] * pol["default_cost_ratio"])
    if base["unit_cost"].isna().any():
        notes.append("Some products have neither a cost nor a price: stock values count them at zero.")
        base["unit_cost"] = base["unit_cost"].fillna(0.0)
        base["unit_price"] = base["unit_price"].fillna(0.0)
    base["lead_time_weeks"] = base["lead_time_weeks"].fillna(pol["default_lead_time_weeks"]).clip(lower=0)
    base["lead_time_sd_weeks"] = base["lead_time_sd_weeks"].fillna(pol["default_lead_time_sd_weeks"]).clip(lower=0)
    base["case_pack"] = base["case_pack"].fillna(1).clip(lower=1).round()
    base["moq"] = base["moq"].fillna(0).clip(lower=0).round()
    base["supplier"] = base["supplier"].fillna("Unassigned supplier").astype(str)
    names = sales.groupby("sku")["sku"].first()
    base["product_name"] = base["product_name"].fillna(names.reindex(base.index)).astype(str)
    base["category"] = base["category"].fillna("Uncategorised").astype(str)
    return base, notes
