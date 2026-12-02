# SKILLS.md

## Onboard a new retailer
1. Ask for two years of daily store-product sales with closing stock, the product master (pack sizes, shelf life, cost, price), the promotion calendar and the order calendar.
2. Copy a file in `config/clients/` and fill in `contract.columns`, `date_format`, `promo_true`, `price_scale`, `returns`, `units` and `missing_rows`.
3. Run `sda onboard <client>` and read the report with the client's data team: resent rows, refunds, case rows, outages and quarantined cells should all be explained before training.
4. Run `sda plan <client>`; compare the plan's order lines with what the buyers ordered for the same day.
5. Agree the cost of a lost sale (`lost_sale_multiplier`) and of holding stock with the client before trusting the service levels.

## Change the model
1. Add a candidate under `release_candidates` in `config/engine.yaml` on a branch.
2. `sda dev`, then read the release-gate table: it ships only if it is not worse on held-back weeks and stays within the bias limit.

## Read a store alert
1. An alert means a store sold more or less than forecast, by more than 3.5 standard errors over 14 days, on shelves that did not run empty.
2. Ask the store or the area manager what changed (a competitor, roadworks, a refit). The correction stays until the next retrain; remove it by hand if the cause was one-off.

## Read a data alert
1. Quarantined cells mean the export sent quantities that cannot be right (a fraction of a single item). Those days are filled with the forecast.
2. Send the client's data team the product list and first day from `sda onboard`; most often a supplier or category changed unit.
