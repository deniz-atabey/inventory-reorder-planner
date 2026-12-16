"""Recognise an uploaded file by its columns, so the user can drop every file at once.

Checked in an order that keeps look-alikes apart: a stock file has on-hand
quantities; a sales file has a date and a quantity; a product card has a SKU
plus at least one planning field (supplier, lead time, cost, pack, minimum).
"""

from __future__ import annotations

import pandas as pd

from stock_kit.readers import ReaderError, Source, find_columns, read_table
from stock_kit.schema import (CARD_COLUMNS, CARD_SIGNALS, SALES_COLUMNS, SALES_REQUIRED, STOCK_COLUMNS,
                              STOCK_REQUIRED)

KINDS: dict[str, str] = {
    "sales": "Sales history",
    "stock": "Stock levels",
    "card": "Product card",
    "unknown": "Not recognised",
}


def kind_of_columns(df: pd.DataFrame) -> str:
    """Kind decided from the header row only."""
    def has(wanted: dict, required: tuple[str, ...]) -> dict | None:
        try:
            return find_columns(df, wanted, required, "")
        except ReaderError:
            return None

    if has(STOCK_COLUMNS, STOCK_REQUIRED):
        return "stock"
    if has(SALES_COLUMNS, SALES_REQUIRED):
        return "sales"
    card = has(CARD_COLUMNS, ("sku",))
    if card and any(card.get(c) for c in CARD_SIGNALS):
        return "card"
    return "unknown"


def detect_kind(source: Source) -> str:
    """One of KINDS for a file (``unknown`` when it cannot be read or matched)."""
    try:
        head = read_table(source).head(0)
    except ReaderError:
        return "unknown"
    return kind_of_columns(head)
