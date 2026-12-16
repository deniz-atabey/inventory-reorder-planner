-- ABC ranking: each product's share of revenue and the cumulative share of the products ranked above it.
WITH r AS (
    SELECT sku, SUM(revenue) AS revenue
    FROM weekly
    WHERE week >= ?
    GROUP BY sku
)
SELECT
    sku,
    revenue,
    revenue / NULLIF(SUM(revenue) OVER (), 0) AS share,
    COALESCE(SUM(revenue) OVER (ORDER BY revenue DESC, sku ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0)
        / NULLIF(SUM(revenue) OVER (), 0) AS share_before
FROM r
ORDER BY revenue DESC, sku
