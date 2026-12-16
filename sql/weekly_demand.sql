-- Weekly demand per product and location (weeks start on Monday).
-- demand   : units sold, with one-off bulk sales counted at the product's usual maximum
-- units    : units sold as recorded
-- returns  : units returned (negative quantities)
-- revenue  : units sold x unit price
SELECT
    sku,
    location,
    CAST(date_trunc('week', date) AS DATE)                           AS week,
    SUM(CASE WHEN quantity > 0 THEN demand_qty ELSE 0 END)           AS demand,
    SUM(CASE WHEN quantity > 0 THEN quantity ELSE 0 END)             AS units,
    SUM(CASE WHEN quantity < 0 THEN -quantity ELSE 0 END)            AS returns,
    SUM(CASE WHEN quantity > 0 THEN quantity * unit_price ELSE 0 END) AS revenue
FROM lines
WHERE date < ?
GROUP BY ALL
ORDER BY sku, location, week
