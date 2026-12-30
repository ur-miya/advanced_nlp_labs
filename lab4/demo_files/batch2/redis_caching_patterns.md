# Redis caching patterns

## Cache-aside
The application checks Redis first and loads data from the database on a miss, then writes it back with a time to live. This keeps the cache small but allows a stale read after a database update.

## Write-through
Every write goes to the cache and the database in one operation, so reads are always fresh. The price is slower writes and cache entries that may never be read.

## Eviction and expiry
Redis can evict least recently used keys when memory is full. Short expiry times limit staleness but increase the load on the database.
