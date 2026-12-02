# 3. Choose service levels by replaying the retailer's own weeks

## Context
The textbook newsvendor ratio needs the cost of one unit too many. For fresh goods that depends on whether a leftover unit sells before it expires, which depends on the order cycle and the shelf life. The formula alone set service levels too low for fresh goods on the dev runs.

## Decision
For each category, replay the eight held-back weeks of history under several service levels, using the retailer's own sales with sold-out days unconstrained as demand, and keep the cheapest. The cost formula stays as a what-if.

## Consequences
Service levels come from evidence the client can inspect. The replay uses estimated demand on sold-out days, so it can be wrong where history ran out of stock often.
