# Inventory Reorder Planner

**English** · [Türkçe](README.tr.md)

**What to order this week, how much, and from whom.** Upload your sales history and stock levels; get a
forecast per product, safety stock by product class, order quantities rounded to case packs and minimum
orders, and a ready purchase order per supplier, plus the products about to run out, the stock tying up
cash, and the transfers between locations that save an order.

**[Try the live app →](https://inventory-reorder-planner-cyqlkvlf4ef3arxxqouqqy.streamlit.app/)** (demo store built in, or upload your own files)

![Demo](docs/screenshots/demo.gif)

Your best-seller may be about to run out while months of slow stock sit in the warehouse. A weekly reorder
done from memory or from "what sold last month" misses both, and it misses them worst in the season, when
it matters most. This tool turns the weekly order into a calculation you can check.

## What it gives you

| | |
|---|---|
| **This week's purchase orders** | per supplier, with quantity, case pack, MOQ, cost and arrival date; one Excel sheet per supplier |
| **Run-out risk** | products whose stock will not last until a delivery could arrive, with the order to place now |
| **Capital tied up** | stock beyond 26 weeks of forecast demand, and products with no sales for 12+ weeks |
| **Transfers** | a location with 8+ weeks of stock next to one with under 2: move it instead of buying more |
| **Season warnings** | products whose demand is about to rise or fall, so the order follows the season, not last month |
| **MOQ warnings** | suppliers whose minimum order buys far more than the product needs |
| **Policy test** | the last 26 weeks replayed on your own demand: this policy against simple rules |

On the demo store (200 products, 6 suppliers, 3 warehouses, plan for the week of 5 Dec 2011):

| Order this week | Run-out risk | Stock value | Capital tied up | Forecast error |
|---|---|---|---|---|
| **£110,978**, 81 lines, 6 suppliers | **12 products**, 4 of them A items | £230,826, 11 weeks of cover | **£21,644** | 28% WAPE |

![Overview](docs/screenshots/overview.png)

## Does it work? The policy test on real demand

The last 26 weeks (6 Jun – 28 Nov 2011, including the autumn peak) are replayed week by week on the real
demand. Each week every policy sees only the past, orders, and receives the order after the product's
lead time; demand that finds no stock is lost.

| Policy | Demand served | Served Sep–Nov | Lost sales | Lost sales Sep–Nov | Average stock |
|---|---|---|---|---|---|
| Rule of thumb: every 4 weeks, reorder last 4 weeks' sales | 71.9% | 63.5% | £466,698 | £362,329 | £108,615 |
| Same stock, flat 4-week average | 91.3% | 89.2% | £149,398 | £106,489 | £224,453 |
| **This tool** | **93.6%** | **93.6%** | **£115,924** | **£69,629** | £224,454 |

The middle policy is built to hold **the same average stock value** as the tool over the 26 weeks, so the
gap between them is what the forecast and the class-based safety stock add, not extra money in stock.
**In the peak, it loses 35% less in sales** (£69,629 vs £106,489). The tool does not hold more stock over
the period; it holds it at a different time, building up ahead of the peak (in Sep–Nov its average stock
is £276,507 against £259,870, lower before). The rule of thumb holds half the stock and serves 63.5% of
peak demand; it is shown because it is what many shops actually do. The peak months are a setting
(Sep–Nov for this gift wholesaler), so the same test reads your own busy season.

![Policy test](docs/screenshots/policy_test.png)

## How the plan is calculated

1. **Clean demand.** Weekly units sold per product and location (weeks start on Monday). A one-off bulk
   line more than 10× the product's usual line and above its 99th percentile counts at that percentile; the
   data check reports it (demo: 1,350 lines, 313,485 units, 14% of units). Returns are kept apart. An
   incomplete last week is left out, so the plan is for the Monday after the last full week.
2. **Classify.** ABC by revenue over the last 52 weeks (80% / 15% / 5%); XYZ by how much weekly demand
   varies once the season is taken out (X < 0.5, Y < 1.0, Z above). Service level by class: A 98%, B 95%,
   C 90% (adjustable).
3. **Forecast.** Two years of weekly data are too short for a weekly Holt-Winters model, so the season is
   measured from total demand of the product's category (or the whole store), and blended with the
   product's own pattern when it has 60+ weeks of history. Six simple methods (4- and 8-week averages and
   two exponential smoothings on season-adjusted demand, a plain 8-week average, and "same weeks last year
   × growth") are backtested on the last 12 weeks, 4 weeks ahead; the lowest WAPE wins, per product.
4. **Policy** (periodic review, every week):
   - safety stock = z × √((L+R)·σ² + d²·σL²), where σ is the backtest error as a share of demand, so it
     grows in the season
   - reorder point = forecast demand over lead time + review week + safety stock
   - order-up-to = reorder point + forecast demand over the order cycle (4 weeks)
   - below the reorder point: order up to the target, rounded up to the case pack and the MOQ; no order if
     the season ends before the delivery would arrive (a Christmas item in December waits for next year)
5. **Locations.** Orders are planned for the whole network; each location's share of demand comes from its
   last 26 weeks, and stock is moved when one location has 8+ weeks and another under 2.
6. **Checks.** Location stock adds up to the network total, weekly demand to the cleaned sales lines,
   every product has a forecast, purchase-order lines add up to the supplier totals. The app shows them.

Backtest during the Sep–Nov 2011 peak (4 weeks ahead, 200 products, see the notebook):

| | WAPE | Bias |
|---|---|---|
| This tool (best method per product, season-aware) | **36.7%** | **−9.4%** |
| Flat 8-week average | 39.3% | −20.6% |
| Last 4 weeks' sales | 39.4% | −17.0% |

Flat averages run behind a rising season: they come in too low week after week, which is when shelves empty.

| Product plan | Stock health |
|---|---|
| ![Product plan](docs/screenshots/product_plan.png) | ![Stock health](docs/screenshots/stock_health.png) |

| Purchase orders | Locations |
|---|---|
| ![Purchase orders](docs/screenshots/purchase_orders.png) | ![Locations](docs/screenshots/locations.png) |

## Use it with your own files

Choose **Upload my own files** and drop everything at once. Each file is recognised by its columns, and
you can change the type if it guessed wrong.

| File | Needed | Columns |
|---|---|---|
| Sales history | yes | `date`, `sku`, `quantity`; optional `location`, `unit_price`, `order_id`. A Shopify *Orders* export works as it is. At least 6 months; 60+ weeks lets it measure your season, 38+ weeks runs the policy test. |
| Stock levels | for order quantities | `sku`, `on_hand`; optional `location`, `on_order`, `committed`. A Shopify *Inventory* export (On hand, Incoming, Committed) works as it is. |
| Product card | optional | `sku`, `supplier`, `lead_time_weeks` or `lead_time_days`, `unit_cost`, `case_pack`, `moq`, `category` |

Missing values get defaults (lead time 4 weeks, case pack 1, no MOQ, cost 50% of price) and the data check
says which. With a sales file only, it still shows forecasts, safety stock and reorder points. Files are
not stored. CSV, TSV, Excel and `.gz` are accepted; US and European number and date formats are both read.

![Upload](docs/screenshots/upload.png)

## The demo data: what is real and what is not

- **Real:** weekly demand of 200 products from the UCI [Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii)
  dataset (D. Chen, CC BY 4.0, [doi:10.24432/C5CG6D](https://doi.org/10.24432/C5CG6D)), a UK online gift
  wholesaler, Dec 2009 – Dec 2011. The products are the top 80 by revenue plus 120 spread across the rest of
  the catalogue, so slow and erratic items are in it too. The season, the backtest and the policy test come
  from this real demand.
- **Synthetic** (`scripts/prepare_demo.py`, fixed seed): suppliers, lead times, costs, case packs, MOQs,
  the split of customers over three warehouses, and today's stock. Five situations were planted on
  purpose and written to `sample_data/answer_key/stories.json`: 2 A items about to run out, 6 C items with
  35–60 weeks of stock, 2 products stuck in the wrong warehouse, 2 products whose MOQ is 20 weeks of demand,
  and 6 real products that stopped selling given stock. The tool finds all 18 (tested). Their counts reflect
  the generator, not a real warehouse.
- **Limits.** Lost sales are counted against recorded demand; in reality some customers would have waited.
  The forecast still errs by 28% of units sold over 4 weeks (WAPE), which is what the safety stock is
  sized for. Slow items with many zero weeks would suit Croston-type methods, not built here.

## Run it

```bash
python -m venv .venv
.venv/Scripts/activate            # Windows; source .venv/bin/activate elsewhere
pip install -r requirements.txt
streamlit run app.py
```

Command line, writes the Excel workbook:

```bash
python -m stock_kit run                    # the demo store
python -m stock_kit run path/to/folder     # your sales, stock and product card files
```

Rebuild the demo data from the source (downloads about 45 MB):

```bash
python scripts/download_data.py
python scripts/prepare_demo.py
```

Tests (`pip install -r requirements-dev.txt`): `pytest` runs 37 tests: readers and file detection (including
day-first dates), demand cleaning, policy math on hand-worked tables, case-pack and MOQ rounding, transfers, forecasts, the planted
stories, short histories, the Excel workbook and the app.

## Project layout

```
app.py                  Streamlit app
stock_kit/              the engine (no Streamlit inside)
  readers, schema, detect, loaders   files in, columns recognised, defaults filled
  demand.py + sql/      weekly demand and ABC ranking in DuckDB
  classify, forecast, policy, allocate, simulate, insights, engine
  charts.py, report.py  Plotly charts, Excel workbook
  __main__.py           command line
configs/default_settings.yaml   service levels, order cycle, thresholds
scripts/                download and demo generator
sample_data/            the demo store and its answer key
notebooks/case_study.ipynb      the analysis behind the numbers above
tests/
```

Python 3.11 · pandas · NumPy · DuckDB · Streamlit · Plotly · openpyxl. MIT licence.
