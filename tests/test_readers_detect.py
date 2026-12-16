import gzip

import pandas as pd

from stock_kit.detect import detect_kind
from stock_kit.loaders import complete_card, load_card, load_sales, load_stock
from stock_kit.schema import load_settings

SALES = b"Order Date;SKU;Qty;Unit Price;Location\n03/01/2024;A1;2;1,50;North\n04/01/2024;A1;-1;1,50;North\n"
SHOPIFY_STOCK = b"Handle,SKU,Location,On hand,Incoming,Committed\nmug,A1,Main,12,6,2\nmug,A1,Main,3,0,0\n"
CARD = b"sku,supplier,lead_time_days,unit_cost,case_pack,moq\nA1,Acme,21,0.8,6,12\n"


def test_detects_each_kind_from_columns():
    assert detect_kind(SALES) == "sales"
    assert detect_kind(SHOPIFY_STOCK) == "stock"
    assert detect_kind(CARD) == "card"
    assert detect_kind(b"foo,bar\n1,2\n") == "unknown"


def test_reads_gzip_and_european_numbers():
    sales, _ = load_sales(gzip.compress(SALES))
    assert list(sales["quantity"]) == [2, -1]
    assert sales["unit_price"].iloc[0] == 1.5
    assert sales["location"].iloc[0] == "North"


def test_shopify_stock_is_summed_per_sku_and_location():
    stock, _ = load_stock(SHOPIFY_STOCK)
    row = stock.iloc[0]
    assert (row["on_hand"], row["on_order"], row["committed"]) == (15, 6, 2)


def test_card_lead_days_become_weeks():
    card, _ = load_card(CARD)
    assert card.loc[card["sku"] == "A1", "lead_time_weeks"].iloc[0] == 3


def test_missing_card_gets_defaults_and_says_so():
    sales = pd.DataFrame({"date": pd.to_datetime(["2024-01-01"]), "sku": ["A1"], "quantity": [1],
                          "unit_price": [10.0], "location": ["All"]})
    card, notes = complete_card(None, pd.Index(["A1"]), sales, load_settings())
    assert card.loc["A1", "unit_cost"] == 5.0
    assert card.loc["A1", "case_pack"] == 1
    assert notes and "No product card" in notes[0]


def test_ambiguous_day_first_dates_are_read_as_neighbouring_days():
    # 1-12 January written day-first: every value also fits month-first (Jan-Dec)
    days = pd.date_range("2024-01-01", "2024-01-12")
    body = "date,sku,quantity\n" + "".join(f"{d:%d/%m/%Y},A1,1\n" for d in days)
    sales, _ = load_sales(body.encode())
    assert sales["date"].min() == pd.Timestamp("2024-01-01")
    assert sales["date"].max() == pd.Timestamp("2024-01-12")


def test_ambiguous_month_first_dates_stay_month_first():
    days = pd.date_range("2024-03-01", "2024-03-12")
    body = "date,sku,quantity\n" + "".join(f"{d:%m/%d/%Y},A1,1\n" for d in days)
    sales, _ = load_sales(body.encode())
    assert sales["date"].max() == pd.Timestamp("2024-03-12")
