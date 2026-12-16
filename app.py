"""Inventory Reorder Planner: Streamlit app.

Drop your sales history, stock levels and product card (or use the demo
store) and get what to order this week, per supplier, with the products
about to run out, stock tied up, transfers between locations, and a test of
the policy against your own past demand.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from stock_kit import charts, report
from stock_kit.detect import KINDS, detect_kind
from stock_kit.engine import Inputs, Result, load_demo, run
from stock_kit.forecast import METHOD_LABELS
from stock_kit.loaders import load_card, load_sales, load_stock
from stock_kit.readers import ReaderError
from stock_kit.schema import load_settings
from stock_kit.simulate import MONTHS, POLICY_LABELS

ROOT = Path(__file__).parent
DEMO_DIR = ROOT / "sample_data"
DEMO, UPLOAD = "Demo store (real demand)", "Upload my own files"
KIND_OPTIONS = list(KINDS)

st.set_page_config(page_title="Inventory Reorder Planner", page_icon="📦", layout="wide")
st.markdown(
    """
    <style>
    .block-container {padding-top: 2rem; max-width: 1400px;}
    h1 {font-size: 2.1rem !important; margin-bottom: 0 !important;}
    .subtitle {color: #666; font-size: 1.05rem; margin: 0.2rem 0 1.4rem 0;}
    .card {border: 1px solid #e6e8eb; border-left: 4px solid #257de0; border-radius: 8px;
           padding: 0.9rem 1.1rem; height: 100%; background: #fff;}
    .card.high {border-left-color: #ec4647;}
    .card.medium {border-left-color: #f47230;}
    .card h4 {margin: 0 0 0.4rem 0; font-size: 1.05rem; color: #191919;}
    .card p {margin: 0 0 0.35rem 0; color: #333; font-size: 0.92rem; line-height: 1.45;}
    .card .meta {color: #666; font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.03em;}
    .card .action {color: #257de0; font-weight: 600; font-size: 0.9rem;}
    div[data-testid="stMetric"] {background: #f5f7fa; border-radius: 8px; padding: 0.8rem 1rem;}
    div[data-testid="stMetricLabel"] p {color: #666; font-size: 0.85rem;}
    .section-note {color: #666; font-size: 0.92rem; margin-top: -0.6rem;}
    </style>
    """,
    unsafe_allow_html=True,
)


# --- cached work ---------------------------------------------------------------------------------

@st.cache_data(show_spinner="Planning the demo store: forecasting 200 products and replaying 26 weeks…")
def run_demo(settings_json: str) -> Result:
    return run(load_demo(), json.loads(settings_json))


@st.cache_data(show_spinner=False)
def detect(data: bytes) -> str:
    return detect_kind(data)


@st.cache_data(show_spinner="Reading your files, forecasting every product and testing the policy…")
def run_files(files: tuple[tuple[str, str, bytes], ...], settings_json: str) -> tuple[Result, list[str]]:
    notes: list[str] = []
    sales, stock, card = [], None, None
    for kind, name, data in files:
        if kind == "sales":
            t, n = load_sales(data, name)
            sales.append(t)
            notes += n
        elif kind == "stock":
            if stock is not None:
                notes.append(f"More than one stock file: only the first was used, {name} was skipped.")
                continue
            stock, n = load_stock(data, name)
            notes += n
        elif kind == "card":
            if card is not None:
                notes.append(f"More than one product card: only the first was used, {name} was skipped.")
                continue
            card, n = load_card(data, name)
            notes += n
        else:
            notes.append(f"{name}: not recognised, skipped. Set its type in the file list if it is one of ours.")
    result = run(Inputs(pd.concat(sales, ignore_index=True), stock, card, notes), json.loads(settings_json))
    return result, []


# --- helpers -------------------------------------------------------------------------------------

def money(x: float, cur: str, d: int = 0) -> str:
    return "–" if pd.isna(x) else f"{cur}{x:,.{d}f}"


def card_html(row: pd.Series, cur: str) -> str:
    ex = "".join(f"<p>• <b>{e['product_name']}</b> ({e['sku']}): {e['action']}</p>" for e in row["examples"])
    more = f"<p class='meta'>and {row['count'] - 3} more in the list below</p>" if row["count"] > 3 else ""
    stake = (f" · {money(row['impact'], cur)} {row['impact_label']}" if row["impact"] >= 1 else "")
    return (f"<div class='card {row['severity']}'><p class='meta'>{row['count']} product"
            f"{'s' if row['count'] != 1 else ''}{stake}</p><h4>{row['title']}</h4>{ex}{more}</div>")


def styled(df: pd.DataFrame, cur: str):
    fmt = {}
    for c in df.columns:
        key = next((k for k, v in report.LABELS.items() if v == c), c)
        if key in report.MONEY:
            fmt[c] = lambda v, cur=cur: "–" if pd.isna(v) else f"{cur}{v:,.2f}"
        elif key in report.INTS:
            fmt[c] = "{:,.0f}"
        elif key in report.DECS:
            fmt[c] = "{:,.1f}"
        elif key in report.PCTS:
            fmt[c] = "{:.0%}"
        elif key == "arrival":
            fmt[c] = lambda v: "–" if pd.isna(v) else f"{v:%d %b %Y}"
    return df.style.format(fmt, na_rep="–")


def table(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    out = df[[c for c in cols if c in df]].copy()
    for c in out.columns:
        if out[c].dtype == bool:
            out[c] = out[c].map({True: "yes", False: ""})
    return out.rename(columns=report.LABELS)


# --- sidebar ------------------------------------------------------------------------------------

defaults = load_settings()
with st.sidebar:
    st.header("📦 Your data")
    source = st.radio("Data source", [DEMO, UPLOAD], label_visibility="collapsed")
    uploads = []
    if source == UPLOAD:
        uploads = st.file_uploader("Drop all your files here", type=["csv", "txt", "tsv", "xlsx", "gz"],
                                   accept_multiple_files=True)
        st.caption("Each file is recognised by its columns. Nothing is stored: your files stay in this session.")
    with st.expander("Which files do I need?"):
        st.markdown(
            """
**Sales history** (required): one row per sale or per day, with `date`, `sku`, `quantity`; optional
`location`, `unit_price`, `order_id`. Negative quantities are returns. At least 6 months; two years lets the
tool learn your season. A Shopify *Orders* export works as it is.

**Stock levels** (for order quantities): `sku`, `on_hand`; optional `location`, `on_order`, `committed`.
A Shopify *Inventory* export (On hand, Incoming, Committed per location) works as it is.

**Product card** (optional): `sku`, `supplier`, `lead_time_weeks` (or `lead_time_days`), `unit_cost`,
`case_pack`, `moq`, `category`. Missing values get defaults, and the data check says which.
            """
        )
    c1, c2 = st.columns(2)
    c1.download_button("Stock example", (DEMO_DIR / "stock_levels.csv").read_bytes(),
                       file_name="stock_levels_example.csv", mime="text/csv", width="stretch")
    c2.download_button("Card example", (DEMO_DIR / "product_card.csv").read_bytes(),
                       file_name="product_card_example.csv", mime="text/csv", width="stretch")
    with st.expander("Planning settings"):
        pol = defaults["policy"]
        sl = {c: st.slider(f"Service level, {c} items", 0.80, 0.995, float(pol["service_level"][c]), 0.005,
                           format="%.3f", help="Chance of not running out before the next delivery.")
              for c in "ABC"}
        cycle = st.slider("Order cycle (weeks)", 1, 12, int(pol["order_cycle_weeks"]),
                          help="An order covers this many weeks beyond lead time + one week of review.")
        excess = st.slider("Stock counted as excess after (weeks)", 8, 52,
                           int(defaults["thresholds"]["excess_cover_weeks"]))
        currency = st.text_input("Currency symbol", defaults["currency"], max_chars=4)
        peak = st.multiselect("Peak months, shown apart in the policy test", list(range(1, 13)),
                              default=defaults["simulation"]["peak_months"], format_func=lambda m: MONTHS[m - 1],
                              help="Your busy season. The demo store, a gift wholesaler, peaks before Christmas.")
    settings = load_settings()
    settings["policy"]["service_level"] = sl
    settings["policy"]["order_cycle_weeks"] = cycle
    settings["thresholds"]["excess_cover_weeks"] = excess
    settings["currency"] = currency
    settings["simulation"]["peak_months"] = sorted(peak)
    settings_json = json.dumps(settings, sort_keys=True)

st.title("Inventory Reorder Planner")
st.markdown('<p class="subtitle">What to order this week, how much, and from whom: forecast from your own sales, '
            "safety stock by product class, rounded to case packs and minimum orders, as a purchase order per "
            "supplier.</p>", unsafe_allow_html=True)

# --- load ---------------------------------------------------------------------------------------

try:
    if source == DEMO:
        result = run_demo(settings_json)
        source_label = "Demo store"
        st.info("**Demo store.** Real weekly demand of 200 products from the UCI *Online Retail II* dataset "
                "(a UK online gift wholesaler, Dec 2009 – Dec 2011). Suppliers, lead times, costs, three "
                "warehouses and today's stock are synthetic, with five situations planted on purpose for the tool "
                "to find. Choose **Upload my own files** in the sidebar to plan your own store.", icon="💡")
    else:
        if not uploads:
            st.markdown("### Your reorder plan in three steps")
            s1, s2, s3 = st.columns(3)
            s1.markdown("**1. Export**\n\nYour sales history (order lines or daily sales per SKU) and, for order "
                        "quantities, today's stock. See *Which files do I need?* in the sidebar.")
            s2.markdown("**2. Drop them in**\n\nAll at once, in the sidebar. Each file is recognised by its "
                        "columns; add a product card for suppliers, lead times, case packs and minimum orders.")
            s3.markdown("**3. Order**\n\nThis week's purchase orders per supplier, products about to run out, "
                        "stock tied up, transfers, and an Excel workbook. Your files are not stored.")
            st.stop()
        guesses = [detect(f.getvalue()) for f in uploads]
        counts = pd.Series(guesses).value_counts()
        unknown = int(counts.get("unknown", 0))
        summary = ", ".join(f"{n} {KINDS[k].lower()}" for k, n in counts.items() if k != "unknown")
        with st.expander(f"{len(uploads)} files: {summary}" + (f", **{unknown} not recognised**" if unknown else "")
                         + " · check or change a type", expanded=bool(unknown) or len(uploads) <= 6):
            picked: list[tuple[str, str, bytes]] = []
            for i, (f, guess) in enumerate(zip(uploads, guesses)):
                data = f.getvalue()
                a, b = st.columns([2, 2])
                a.markdown(f"**{f.name}**  \n{len(data) / 1024:,.0f} KB")
                kind = b.selectbox("Type", KIND_OPTIONS, index=KIND_OPTIONS.index(guess), format_func=KINDS.get,
                                   key=f"kind_{i}_{f.name}", label_visibility="collapsed")
                picked.append((kind, f.name, data))
        if not any(k == "sales" for k, _, _ in picked):
            st.warning("Add a sales history file: dates, SKUs and quantities sold.", icon="📄")
            st.stop()
        result, _ = run_files(tuple(picked), settings_json)
        source_label = ", ".join(sorted({n for _, n, _ in picked}))[:180]
except ReaderError as e:
    st.error(str(e), icon="⚠️")
    st.stop()

r = result
cur = r.settings["currency"]
s = r.summary
plan = r.plan

# --- data check ---------------------------------------------------------------------------------

all_ok = all(ok for _, ok, _ in r.checks)
st.caption(f"**{s['products']} products** · sales {s['history_start']:%d %b %Y} to "
           f"{r.decision - pd.Timedelta(days=1):%d %b %Y} ({s['weeks']} weeks) · plan for the week of "
           f"**{r.decision:%d %b %Y}** · " + ("all checks passed ✓" if all_ok else "**some checks need a look**"))
with st.expander("Data check: what was cleaned, assumed and verified", expanded=not all_ok):
    st.dataframe(pd.DataFrame([(n, "✓" if ok else "✗", d) for n, ok, d in r.checks], columns=["Check", "", "Detail"]),
                 hide_index=True, width="stretch")
    for n in r.notes:
        st.markdown(f"- {n}")

# --- KPIs ---------------------------------------------------------------------------------------

k = st.columns(5)
if r.has_stock:
    k[0].metric("Order this week", money(s["order_value"], cur),
                f"{s['order_lines']} lines, {s['suppliers_to_order']} suppliers", delta_color="off", delta_arrow="off",
                help="Products below their reorder point, ordered up to their target, rounded to case pack and MOQ.")
    k[1].metric("Run-out risk", f"{s['stockout_risk']}",
                f"products, {s['stockout_risk_a']} A items", delta_color="off", delta_arrow="off",
                help="Stock on hand and on order is less than the forecast demand during the supplier's lead time.")
    k[2].metric("Stock value", money(s["stock_value"], cur), f"{s['median_cover']:.0f} weeks of cover",
                delta_color="off", delta_arrow="off", help="On hand at unit cost; weeks of cover at the forecast rate.")
    k[3].metric("Capital tied up", money(s["excess_value"] + s["dead_stock_value"], cur),
                f"over {r.settings['thresholds']['excess_cover_weeks']} weeks or idle", delta_color="off", delta_arrow="off",
                help="Stock beyond the excess threshold at the forecast rate, plus stock of products with no sales "
                     f"for {r.settings['thresholds']['dead_stock_weeks']}+ weeks.")
else:
    k[0].metric("Products planned", f"{s['products']}")
    k[1].metric("A items", f"{(plan['abc'] == 'A').sum()}")
    k[2].metric("Forecast, next 4 weeks", f"{plan['forecast_4w'].sum():,.0f} units")
    k[3].metric("Safety stock", f"{plan['safety_stock'].sum():,.0f} units")
k[4].metric("Forecast error", f"{s['wape']:.0%}", "WAPE, last 12 weeks", delta_color="off", delta_arrow="off",
            help="Backtest: each method forecast 4 weeks ahead from each of the last 12 weeks; the best method "
                 "per product is used. Weighted by units sold.")

# --- this week ----------------------------------------------------------------------------------

st.subheader("What to do this week")
cards = r.cards[r.cards["rule"] != "forecast_bias"]
if cards.empty:
    st.success("Nothing urgent: no product runs out before a delivery, no stock sits idle.")
for i in range(0, len(cards), 2):
    cols = st.columns(2)
    for col, (_, row) in zip(cols, cards.iloc[i:i + 2].iterrows()):
        col.markdown(card_html(row, cur), unsafe_allow_html=True)
    st.write("")
if len(r.findings):
    with st.expander(f"All {len(r.findings)} findings, most money at stake first"):
        f = r.findings.sort_values("impact", ascending=False).assign(rule=lambda d: d["rule"].str.replace("_", " "))
        st.dataframe(styled(table(f, ["severity", "rule", "sku", "product_name", "finding", "action", "impact"]), cur),
                     hide_index=True, width="stretch")

# --- tabs ---------------------------------------------------------------------------------------

names = (["Purchase orders"] if r.has_stock else []) + ["Product plan"] + \
        (["Stock health", "Locations"] if r.has_stock else []) + \
        (["Policy test"] if r.simulation is not None else []) + ["Forecast accuracy"]
tabs = dict(zip(names, st.tabs(names)))

if "Purchase orders" in tabs:
    with tabs["Purchase orders"]:
        po = r.purchase_orders
        if po.empty:
            st.success("No product is below its reorder point this week.")
        else:
            a, b = st.columns([1, 1.4])
            with a:
                st.markdown(f"**Order value by supplier** ({len(po)} lines)")
                st.plotly_chart(charts.supplier_orders(po, cur), width="stretch")
            with b:
                pick = st.selectbox("Supplier", ["All suppliers"] + sorted(po["supplier"].unique()))
                show = po if pick == "All suppliers" else po[po["supplier"] == pick]
                st.dataframe(styled(table(show, ["supplier", "sku", "product_name", "order_qty", "case_pack", "moq",
                                                 "unit_cost", "order_value", "arrival"]), cur),
                             hide_index=True, width="stretch", height=360)
            st.caption("Quantities are rounded up to the case pack and the supplier's minimum order. "
                       "The Excel download has a ready purchase-order sheet per supplier.")

with tabs["Product plan"]:
    ranked = plan.sort_values(["stockout_risk", "revenue_52w"], ascending=False)
    options = list(ranked.index)
    sku = st.selectbox("Product", options, format_func=lambda x: f"{x} · {plan.loc[x, 'product_name']}"
                       f" ({plan.loc[x, 'abc_xyz']})")
    p = plan.loc[sku]
    a, b = st.columns([1.5, 1])
    with a:
        st.markdown(f"**Weekly demand and forecast** · method: {p['method_label']}"
                    + (f", backtest error {p['wape']:.0%}" if pd.notna(p["wape"]) else ""))
        st.plotly_chart(charts.demand_and_forecast(r.demand.network.reindex([sku]).fillna(0).iloc[0],
                                                   r.forecast.loc[sku]), width="stretch")
    with b:
        if r.has_stock:
            st.markdown("**Expected stock, next 20 weeks**")
            st.plotly_chart(charts.stock_projection(p["position"], r.forecast.loc[sku], p["reorder_point"],
                                                    p["safety_stock"], p["order_qty"], p["lead_time_weeks"]),
                            width="stretch")
        facts = [("Class", f"{p['abc_xyz']} · service level {p['service_level']:.0%}"),
                 ("Lead time", f"{p['lead_time_weeks']:.0f} weeks ({p['supplier']})"),
                 ("Safety stock", f"{p['safety_stock']:,.0f} units"),
                 ("Reorder point / order-up-to", f"{p['reorder_point']:,.0f} / {p['order_up_to']:,.0f} units")]
        if r.has_stock:
            facts += [("Stock position", f"{p['position']:,.0f} units ({p['cover_weeks']:.1f} weeks)"),
                      ("Order now", f"{p['order_qty']:,.0f} units" + (" (season ends before delivery)"
                                                                       if p["after_season"] else ""))]
        st.markdown("\n".join(f"- **{k}:** {v}" for k, v in facts))
    st.markdown("**Every product** (sort by clicking a column)")
    st.dataframe(styled(table(plan.reset_index(), ["sku", "product_name", "abc_xyz", "supplier", "sales_last_8w",
                                                   "forecast_4w", "on_hand", "on_order", "cover_weeks",
                                                   "safety_stock", "reorder_point", "order_qty", "order_value",
                                                   "stockout_risk"]), cur),
                 hide_index=True, width="stretch", height=380)

if "Stock health" in tabs:
    with tabs["Stock health"]:
        a, b = st.columns(2)
        with a:
            st.markdown("**How long the stock lasts** (products by weeks of cover)")
            st.plotly_chart(charts.cover_bands(plan, cur), width="stretch")
        with b:
            st.markdown("**ABC / XYZ**: who carries the revenue, and how steady the demand is")
            st.plotly_chart(charts.abc_xyz_matrix(plan, "stock_value", cur), width="stretch")
        idle = plan[(plan["excess_value"] > 0) | plan["dead_stock"]].copy()
        idle["tied_up"] = idle["excess_value"].where(~idle["dead_stock"], idle["stock_value"])
        st.markdown(f"**Capital tied up: {len(idle)} products, {money(idle['tied_up'].sum(), cur)}**")
        st.dataframe(styled(table(idle.sort_values("tied_up", ascending=False).reset_index(),
                                  ["sku", "product_name", "abc_xyz", "on_hand", "cover_weeks", "weeks_since_sale",
                                   "dead_stock", "tied_up"]), cur), hide_index=True, width="stretch", height=300)
        st.caption("Christmas items after the season show as excess: they will sell again next November, "
                   "but the money waits until then.")

if "Locations" in tabs:
    with tabs["Locations"]:
        t = r.transfers
        if len(t) == 0:
            st.success("Stock is spread in line with demand: no location runs short while another has plenty.")
        else:
            st.markdown(f"**{len(t)} transfer(s) instead of new orders**")
            st.dataframe(styled(table(t.merge(plan[["product_name"]], left_on="sku", right_index=True),
                                      ["sku", "product_name", "from_location", "to_location", "quantity",
                                       "from_cover_weeks", "to_cover_weeks"]), cur), hide_index=True, width="stretch")
            cols = st.columns(min(len(t["sku"].unique()), 3))
            for col, sk in zip(cols, t["sku"].unique()[:3]):
                with col:
                    st.markdown(f"**{plan.loc[sk, 'product_name']}**: weeks of stock by location")
                    st.plotly_chart(charts.location_cover(r.locations, sk), width="stretch")
        with st.expander("Stock by location"):
            st.dataframe(styled(table(r.locations.merge(plan[["product_name"]], left_on="sku", right_index=True),
                                      ["sku", "product_name", "location", "on_hand", "on_order", "share",
                                       "forecast_week", "cover_weeks"]), cur), hide_index=True, width="stretch")

if "Policy test" in tabs:
    with tabs["Policy test"]:
        sim = r.simulation
        sm = sim.summary
        tool, flat, rule = sm.loc["tool"], sm.loc["flat_same_stock"], sm.loc["rule_of_thumb"]
        st.markdown(
            f"The last **{len(sim.weekly['week'].unique())} weeks** ({sim.start:%d %b} – {sim.end:%d %b %Y}) replayed "
            "with your real demand. Each week the tool only sees the weeks before it, re-picks the forecast method "
            "and orders; deliveries arrive after each product's lead time; demand without stock is lost.")
        has_peak = len(sim.season_weeks) > 0

        def in_peak(row):
            return f"{row['fill_rate_season']:.1%} in {sim.season_label}" if has_peak else None

        m = st.columns(3)
        m[0].metric("Demand served, this tool", f"{tool['fill_rate_all']:.1%}", in_peak(tool),
                    delta_color="off", delta_arrow="off")
        m[1].metric("Same stock, flat 4-week average", f"{flat['fill_rate_all']:.1%}", in_peak(flat),
                    delta_color="off", delta_arrow="off")
        m[2].metric("Reorder last month's sales", f"{rule['fill_rate_all']:.1%}", in_peak(rule),
                    delta_color="off", delta_arrow="off")
        if not has_peak:
            st.caption(f"The replayed weeks contain no {sim.season_label} weeks, so there is no separate peak figure. "
                       "Set your busy months under Planning settings.")
        st.plotly_chart(charts.simulation_fill(sim.weekly, sim.season_weeks, sim.season_label), width="stretch")
        a, b = st.columns(2)
        with a:
            st.markdown("**Lost sales** (demand that found no stock, at selling price)")
            st.plotly_chart(charts.simulation_bars(sm, "lost_value_all", "Lost sales", cur), width="stretch")
        with b:
            st.markdown("**Average stock value** (at cost)")
            st.plotly_chart(charts.simulation_bars(sm, "avg_stock_value_all", "Average stock", cur), width="stretch")
        timing = (" The tool holds that stock at a different time: it builds up ahead of the peak (average in "
                  f"{sim.season_label} {cur}{tool['avg_stock_value_season']:,.0f} vs "
                  f"{cur}{flat['avg_stock_value_season']:,.0f}).") if has_peak else ""
        st.caption("The middle policy holds the same average stock value as the tool over the whole period but sizes "
                   "it on a flat 4-week average, so the gap between them is what the forecast and the class-based "
                   "safety stock add, not more money in stock." + timing)

with tabs["Forecast accuracy"]:
    acc = plan.groupby("method_label").agg(products=("product_name", "count"), wape=("wape", "median"))
    acc = acc.sort_values("products", ascending=False).reset_index()
    a, b = st.columns([1.25, 1])
    with a:
        st.markdown("**Method picked per product** (lowest backtest error wins)")
        st.dataframe(styled(table(acc, ["method_label", "products", "wape"]), cur), hide_index=True,
                     width="stretch")
    with b:
        st.markdown(
            "- Each method forecasts the next 4 weeks from each of the last 12 weeks; the one with the lowest "
            "error (WAPE: total absolute error / units sold) is used for the product.\n"
            "- Seasonal methods take the season out of past sales (by the product's category, or the whole store) "
            "and put the season of the weeks ahead back in, so a flat average never carries November into January.\n"
            "- One-off bulk sales are capped before forecasting; they show in the data check.")
    st.dataframe(styled(table(plan.reset_index(), ["sku", "product_name", "abc_xyz", "method_label", "wape", "bias",
                                                   "sales_last_8w", "forecast_4w", "forecast_8w"]), cur),
                 hide_index=True, width="stretch", height=320)

# --- export -------------------------------------------------------------------------------------

st.subheader("Download")
e1, e2, e3, _ = st.columns([1.3, 1.2, 1.2, 0.8])
e1.download_button("Excel workbook (PO per supplier)", lambda: report.build_excel(r, source_label),
                   file_name=f"reorder_plan_{r.decision:%Y-%m-%d}.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary",
                   width="stretch", help="Summary, this week's actions, a purchase-order sheet per supplier, "
                                         "product plan, locations, forecast and the policy test.")
e2.download_button("Purchase orders (CSV)", r.purchase_orders.to_csv(index=False).encode("utf-8"),
                   file_name="purchase_orders.csv", mime="text/csv", width="stretch")
e3.download_button("Product plan (CSV)", r.plan.reset_index().to_csv(index=False).encode("utf-8"),
                   file_name="product_plan.csv", mime="text/csv", width="stretch")

with st.expander("How the plan is calculated"):
    st.markdown(
        """
- **Demand** is weekly units sold. A sale larger than 10x the product's usual sale (and above its 99th
  percentile) counts at that percentile; returns are kept apart. An incomplete last week is left out.
- **ABC** ranks products by revenue over the last 52 weeks (A: first 80%, B: next 15%, C: last 5%).
  **XYZ** measures how steady weekly demand is once the season is taken out (X: varies less than 50%, Z: more
  than 100%). The service level follows the class: A 98%, B 95%, C 90% by default.
- **Forecast**: six simple methods, picked per product by a 12-week backtest (see *Forecast accuracy*).
- **Safety stock** = z × √((L+R)·σ² + d²·σL²): L lead time, R review week, d forecast demand per week,
  σ the forecast error (as a share of demand, so it grows in the season), σL the spread of the lead time.
- **Reorder point** = forecast demand over L+R + safety stock. **Order-up-to** = reorder point + forecast demand
  over the order cycle. Below the reorder point, order up to the target, rounded up to case pack and MOQ.
  No order is placed when the season ends before the delivery would arrive.
- **Locations**: orders are planned for the whole network; each location's share of demand comes from its last
  26 weeks. When one location has 8+ weeks and another under 2, stock is moved instead.
- **Checks**: location stock adds up to the network, weekly demand to the cleaned sales, purchase-order lines to
  the supplier totals.
        """
    )
