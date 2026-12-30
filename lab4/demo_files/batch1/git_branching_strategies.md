# Git branching strategies

## Trunk-based development
Developers merge small changes into a single main branch several times a day. Feature flags hide unfinished work, and short-lived branches live for hours rather than weeks.

## GitFlow
GitFlow keeps long-lived develop and main branches plus release and hotfix branches. It fits products with scheduled releases but adds merge overhead.

## Choosing a strategy
Teams that deploy continuously usually prefer trunk-based development. Teams that ship versioned packages often keep release branches for maintenance.
