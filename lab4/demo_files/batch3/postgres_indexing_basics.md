# PostgreSQL indexing basics

## B-tree indexes
The default index type supports equality and range queries and keeps data sorted. Most primary keys and foreign keys rely on it.

## Partial and covering indexes
A partial index covers only rows that match a predicate, which keeps it small. A covering index stores extra columns so a query can be answered without touching the table.

## Cost of indexes
Every index slows down inserts and updates and uses disk space. Unused indexes should be found in the statistics views and dropped.
