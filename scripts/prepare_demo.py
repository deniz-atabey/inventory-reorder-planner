"""Build the demo store: real demand from UCI Online Retail II + a synthetic inventory layer.

Real (from the UCI file, unchanged apart from cleaning):
  every sales line of 200 products, 1 Dec 2009 - 4 Dec 2011 (the half week
  after 4 Dec is left out). Returns (cancelled invoices) stay in as negative
  quantities; postage, fees and manual adjustments are removed.

Synthetic (written here, with a fixed seed):
  - a location for every customer (Central / North / South), so demand per
    warehouse is real demand split by real customers;
  - the product card: supplier, lead time, unit cost, case pack, minimum order;
  - stock on hand and on order per product and location on 5 Dec 2011;
  - five planted situations the tool must find, written to
    sample_data/answer_key/stories.json.

    python scripts/download_data.py
    python scripts/prepare_demo.py
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "sample_data"
SEED = 7
DECISION = pd.Timestamp("2011-12-05")          # Monday after the last full week of data
YEAR_START = DECISION - pd.Timedelta(weeks=52)
LOCATIONS = {"Central": 0.5, "North": 0.3, "South": 0.2}

# supplier: (lead time weeks, lead time sd weeks)
SUPPLIERS = {
    "Kingsway Paper Co": (2, 0.5),
    "Harbor Gifts Ltd": (3, 0.5),
    "Northwind Homeware": (4, 1.0),
    "Meadow Textiles": (5, 1.0),
    "Lumen Lighting": (6, 1.5),
    "Orient Trading": (8, 2.0),
}
CATEGORY_RULES = [  # first match wins
    ("Christmas", r"CHRISTMAS|XMAS|ADVENT|SANTA|REINDEER|SNOWFLAKE|HOLLY|WREATH|BAUBLE"),
    ("Bags & textiles", r"\bBAG\b|BAGS|TOTE|APRON|CUSHION|DOORMAT|TEA TOWEL|PURSE"),
    ("Lighting & candles", r"LIGHT|LANTERN|CANDLE|T-LIGHT|TEALIGHT|NIGHT LIGHT"),
    ("Kitchen & dining", r"MUG|CUP|PLATE|BOWL|TEA|CAKE|LUNCH BOX|JAR|BAKING|NAPKIN|CUTLERY|TRAY|BOTTLE"),
    ("Paper & party", r"PAPER|CARD|WRAP|BUNTING|PARTY|CHAIN|STICKER|NOTEBOOK|PENCIL|ENVELOPE|BALLOON"),
    ("Storage & tins", r"\bTIN\b|TINS|\bBOX\b|BOXES|BASKET|STORAGE|DRAWER|HOOK"),
]
CATEGORY_SUPPLIER = {
    "Christmas": ["Orient Trading"],
    "Bags & textiles": ["Meadow Textiles"],
    "Lighting & candles": ["Lumen Lighting"],
    "Kitchen & dining": ["Northwind Homeware"],
    "Paper & party": ["Kingsway Paper Co"],
    "Storage & tins": ["Harbor Gifts Ltd"],
    "Home decor": ["Harbor Gifts Ltd", "Orient Trading"],
}
PACKS = [1, 2, 4, 6, 12, 24, 48, 96, 144]


def load_raw() -> pd.DataFrame:
    cache = RAW / "online_retail_II.pkl"
    if cache.exists():
        return pd.read_pickle(cache)
    xlsx = RAW / "online_retail_II.xlsx"
    if not xlsx.exists():
        raise SystemExit("Run scripts/download_data.py first.")
    print("Reading the UCI workbook (about two minutes) ...")
    sheets = pd.read_excel(xlsx, sheet_name=None, dtype={"Invoice": str, "StockCode": str})
    df = pd.concat(sheets.values(), ignore_index=True)
    df.to_pickle(cache)
    return df


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Product lines only, priced, up to the end of the data (9 Dec 2011)."""
    d = df.copy()
    d["StockCode"] = d["StockCode"].astype(str).str.strip().str.upper()
    d = d[d["StockCode"].str.match(r"^\d{5}[A-Z]{0,2}$")]
    d = d[(d["Price"] > 0) & (d["Quantity"] != 0)]
    d["Description"] = d["Description"].astype("string").str.replace(r"\s+", " ", regex=True).str.strip()
    return d


def assign_locations(d: pd.DataFrame, rng: np.random.Generator) -> pd.Series:
    customers = np.sort(d["Customer ID"].dropna().unique())
    picks = rng.choice(list(LOCATIONS), size=len(customers), p=list(LOCATIONS.values()))
    loc = d["Customer ID"].map(dict(zip(customers, picks)))
    return loc.fillna("Central")


def category_of(name: str) -> str:
    for cat, pattern in CATEGORY_RULES:
        if pd.Series([name]).str.contains(pattern, case=False, regex=True).iloc[0]:
            return cat
    return "Home decor"


def capped_quantity(lines: pd.DataFrame) -> pd.Series:
    """The generator's own one-off rule (independent of the tool): cap each sale at the product's p99."""
    pos = lines["Quantity"].clip(lower=0)
    p99 = pos.groupby(lines["StockCode"]).transform(lambda x: x[x > 0].quantile(0.99) if (x > 0).any() else 0)
    return np.minimum(pos, p99)


def main() -> None:
    rng = np.random.default_rng(SEED)
    d = clean(load_raw())
    d["location"] = assign_locations(d, rng)
    d["week"] = d["InvoiceDate"].dt.normalize() - pd.to_timedelta(d["InvoiceDate"].dt.day_of_week, unit="D")
    everything = d                      # includes the half week 5-9 Dec 2011: the tool must leave it out
    d = d[d["InvoiceDate"] < DECISION]  # what the generator itself plans from

    # --- product selection: top 80 + an even sample of ranks 81-800 and 801-2500 ------------
    year = d[(d["week"] >= YEAR_START) & (d["Quantity"] > 0)]
    revenue = (year["Quantity"] * year["Price"]).groupby(year["StockCode"]).sum().sort_values(ascending=False)
    ranks = list(revenue.index)
    picks = ranks[:80] + [ranks[i] for i in np.linspace(80, 799, 70).astype(int)] \
        + [ranks[i] for i in np.linspace(800, 2499, 50).astype(int)]
    picks = list(dict.fromkeys(picks))
    band = {s: ("top" if i < 80 else "mid" if i < 150 else "tail") for i, s in enumerate(picks)}
    lines = d[d["StockCode"].isin(picks)].copy()

    # --- sales history (real) ---------------------------------------------------------------
    out = everything[everything["StockCode"].isin(picks)]
    sales = pd.DataFrame({
        "date": out["InvoiceDate"].dt.strftime("%Y-%m-%d"),
        "order_id": out["Invoice"].astype(str),
        "sku": out["StockCode"],
        "location": out["location"],
        "quantity": out["Quantity"].astype(int),
        "unit_price": out["Price"].round(2),
    }).sort_values(["date", "order_id", "sku"], kind="stable")
    OUT.mkdir(parents=True, exist_ok=True)
    sales.to_csv(OUT / "sales_history.csv.gz", index=False, compression="gzip")

    # --- generator's own demand rates (last 52 weeks, one-off sales capped) -------------------
    lines["q"] = capped_quantity(lines)
    recent = lines[lines["week"] >= YEAR_START]
    rate_loc = (recent.groupby(["StockCode", "location"])["q"].sum() / 52).unstack(fill_value=0.0)
    rate_loc = rate_loc.reindex(index=picks, columns=list(LOCATIONS), fill_value=0.0)
    rate = rate_loc.sum(axis=1)
    last12 = lines[lines["week"] >= DECISION - pd.Timedelta(weeks=12)]
    sold12 = last12.groupby("StockCode")["q"].sum().reindex(picks, fill_value=0)
    first_sale = lines[lines["Quantity"] > 0].groupby("StockCode")["InvoiceDate"].min()

    # --- product card -------------------------------------------------------------------------
    names = lines.groupby("StockCode")["Description"].agg(lambda s: s.mode().iloc[0] if not s.mode().empty else "")
    price = recent[recent["Quantity"] > 0].groupby("StockCode")["Price"].median()
    price = price.reindex(picks).fillna(lines.groupby("StockCode")["Price"].median())
    med_line = lines[lines["Quantity"] > 0].groupby("StockCode")["Quantity"].median().reindex(picks)
    card = pd.DataFrame(index=pd.Index(picks, name="sku"))
    card["product_name"] = names.reindex(picks).str.title().str.replace(r"'S\b", "'s", regex=True)
    card["category"] = [category_of(n) for n in names.reindex(picks)]
    card["supplier"] = [rng.choice(CATEGORY_SUPPLIER[c]) for c in card["category"]]
    card["lead_time_weeks"] = card["supplier"].map(lambda s: SUPPLIERS[s][0]).astype(float)
    card["lead_time_sd_weeks"] = card["supplier"].map(lambda s: SUPPLIERS[s][1]).astype(float)
    card["unit_price"] = price.round(2)
    card["unit_cost"] = (price * rng.uniform(0.35, 0.55, len(picks))).round(2)
    card["case_pack"] = [max(p for p in PACKS if p <= max(1, m)) for m in med_line.fillna(1)]
    two_weeks = np.maximum(card["case_pack"], np.ceil(rate * 2 / card["case_pack"]) * card["case_pack"])
    card["moq"] = two_weeks.astype(int)

    # --- stock: normal situation ----------------------------------------------------------------
    # a sensible store holds its lead time plus 1-5 weeks, at the higher of the yearly rate and
    # three quarters of the (peak-season) rate of the last 12 weeks, so growing products are covered too
    recent12 = lines[lines["week"] >= DECISION - pd.Timedelta(weeks=12)]
    rate12 = (recent12.groupby(["StockCode", "location"])["q"].sum() / 12).unstack(fill_value=0.0)
    rate12 = rate12.reindex(index=picks, columns=list(LOCATIONS), fill_value=0.0)
    hold_rate = np.maximum(rate_loc, 0.75 * rate12)
    extra = rng.uniform(1, 5, size=rate_loc.shape)
    weeks_held = pd.DataFrame(extra + card["lead_time_weeks"].to_numpy()[:, None], index=rate_loc.index,
                              columns=rate_loc.columns)
    on_hand = (hold_rate * weeks_held).round().astype(int)
    on_order = pd.Series(0, index=picks)
    arrival = pd.Series(pd.NaT, index=picks, dtype="datetime64[ns]")

    # --- planted stories (disjoint products) -----------------------------------------------------
    full_history = first_sale.reindex(picks) < DECISION - pd.Timedelta(weeks=60)
    used: set[str] = set()

    def choose(candidates: list[str], k: int) -> list[str]:
        out = [s for s in candidates if s not in used][:k]
        used.update(out)
        return out

    not_xmas = card["category"] != "Christmas"
    # dead stock (real: no sales in the last 12 weeks) gets stock that is not moving
    dead = choose([s for s in picks if sold12[s] == 0], 99)
    for s in dead:
        on_hand.loc[s] = 0
        on_hand.loc[s, "Central"] = int(card.loc[s, "case_pack"] * rng.integers(20, 60))
    # 1. A item, long lead time, about one week of stock, nothing on order
    cands = [s for s in ranks[:30] if s in card.index and full_history[s] and not_xmas[s] and rate[s] > 0]
    s1 = choose(sorted(cands, key=lambda s: -card.loc[s, "lead_time_weeks"]), 2)
    for s in s1:
        if card.loc[s, "lead_time_weeks"] < 6:
            card.loc[s, ["supplier", "lead_time_weeks", "lead_time_sd_weeks"]] = ["Orient Trading", 8.0, 2.0]
        on_hand.loc[s] = (rate_loc.loc[s] * 1.0).round().astype(int)
    # 2. C items with 35-60 weeks of stock (not seasonal: the last 12 weeks sold at most 1.3x the yearly rate)
    tail = [s for s in picks if band[s] == "tail" and rate[s] > 0.5 and sold12[s] > 0
            and sold12[s] / 12 <= 1.3 * rate[s] and card.loc[s, "category"] != "Christmas"]
    s2 = choose(tail, 6)
    for s in s2:
        on_hand.loc[s] = (rate_loc.loc[s] * rng.uniform(35, 60)).round().astype(int)
    # 4. stock in North, none in South
    mid = [s for s in picks if band[s] == "mid" and rate_loc.loc[s, "North"] > 1 and rate_loc.loc[s, "South"] > 1
           and sold12[s] > 0]
    s4 = choose(sorted(mid, key=lambda s: -rate[s]), 2)
    for s in s4:
        on_hand.loc[s, "North"] = int(round(rate_loc.loc[s, "North"] * 12))
        on_hand.loc[s, "South"] = 0
        on_hand.loc[s, "Central"] = int(round(rate_loc.loc[s, "Central"] * 5))
    # 5. minimum order of 20 weeks on a fast supplier, stock for about one week
    s5_cands = [s for s in picks if band[s] == "top" and not_xmas[s] and rate[s] > 5 and full_history[s]]
    s5 = choose(s5_cands[10:], 2)
    for s in s5:
        card.loc[s, ["supplier", "lead_time_weeks", "lead_time_sd_weeks"]] = ["Kingsway Paper Co", 2.0, 0.5]
        pack = card.loc[s, "case_pack"]
        card.loc[s, "moq"] = int(np.ceil(rate[s] * 20 / pack) * pack)
        on_hand.loc[s] = (rate_loc.loc[s] * 1.0).round().astype(int)

    # open purchase orders for 30% of the remaining products, delivered to Central
    others = [s for s in picks if s not in used]
    for s in rng.choice(others, size=int(len(others) * 0.3), replace=False):
        pack = card.loc[s, "case_pack"]
        on_order[s] = int(max(pack, np.ceil(rate[s] * 4 / pack) * pack))
        lead = int(card.loc[s, "lead_time_weeks"])
        arrival[s] = DECISION + pd.Timedelta(weeks=int(rng.integers(1, lead + 1)))

    stock = on_hand.stack().rename("on_hand").reset_index()
    stock.columns = ["sku", "location", "on_hand"]
    stock["on_order"] = 0
    stock["next_arrival"] = ""
    central = stock["location"] == "Central"
    stock.loc[central, "on_order"] = stock.loc[central, "sku"].map(on_order).values
    stock.loc[central, "next_arrival"] = stock.loc[central, "sku"].map(arrival).dt.strftime("%Y-%m-%d").fillna("").values
    stock.to_csv(OUT / "stock_levels.csv", index=False)
    card.reset_index().to_csv(OUT / "product_card.csv", index=False)

    stories = {
        "decision_date": DECISION.strftime("%Y-%m-%d"),
        "products": len(picks),
        "stories": {
            "stockout_risk": {"skus": s1, "planted": "A item, lead time 8 weeks, about 1 week of stock, nothing on order"},
            "excess_cover": {"skus": s2, "planted": "C item with 35-60 weeks of stock"},
            "transfer": {"skus": s4, "planted": "12 weeks of stock in North, none in South"},
            "moq_excess": {"skus": s5, "planted": "minimum order = 20 weeks of demand, about 1 week of stock"},
            "dead_stock": {"skus": dead, "planted": "real: no sales in the last 12 weeks; synthetic stock in Central"},
        },
        "season": "real: weekly demand in Sep-Nov is 1.3-1.6x the yearly average; not planted",
    }
    (OUT / "answer_key").mkdir(exist_ok=True)
    (OUT / "answer_key" / "stories.json").write_text(json.dumps(stories, indent=2))
    print(f"{len(picks)} products, {len(sales):,} sales lines, {len(stock)} stock rows")
    for k, v in stories["stories"].items():
        print(f"  {k}: {v['skus']}")


if __name__ == "__main__":
    main()
