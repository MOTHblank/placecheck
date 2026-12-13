# Property search performance

The property list now aggregates matching offers in one joined group. Price drop
still uses a correlated aggregate over the matching offers, so it remains
transactionally consistent with price history and source publication/retention.
The two history indexes cover chronological (including ID tie-breaks) and
minimum/maximum price lookups. They are created concurrently on PostgreSQL.

## Measure before considering a materialized summary

On a representative PostgreSQL dataset, run the following on both the previous
revision and the new revision (after migrating). Use the same dataset and
parameters; repeat on warm caches and compare execution time, shared buffers,
subplan loops and index scans. Run on staging, since ANALYZE executes the query.

```sh
python manage.py shell
```

```python
from apps.properties.selectors import property_search
for params in ({}, {"transaction_type": "sale", "ordering": "-price_drop"},
               {"city": "São Paulo", "min_price": 300000, "ordering": "price"}):
    print(property_search(params)[:100].explain(analyze=True, buffers=True))
```

Also measure pagination counts and detail queries separately. A stored history
summary would require transactional updates on ingestion, history deletion and
source retention changes, plus backfill and consistency checks. Defer that extra
write-path complexity until measured plans show that remaining history
subqueries are a bottleneck.
