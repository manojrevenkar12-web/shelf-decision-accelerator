# 2. Learn demand, not sales: unconstrain sold-out days

## Context
On days the shelf ended empty, sales are only a lower bound on demand. Training on them teaches the model that demand is lower than it is, so the next order is smaller and the shelf empties again. Dropping those days is worse: it keeps only the quiet days. On the first dev run that produced forecasts about 23% low.

## Decision
A first-pass model gives a demand distribution for each day. Sold-out days are replaced by the expected demand given that demand was at least what sold (negative binomial). The production model trains on that history, and the live loop fills new sold-out days the same way.

## Consequences
Forecast bias against true demand is a few percent. The release gate blocks a candidate that skips this step.
