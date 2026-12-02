# 1. The data contract runs before anything learns

## Context
Every retailer's export is different and has mistakes nobody mentions: files sent twice, refunds as negative rows, cases reported as units, outages that look like zero sales, units that change without notice.

## Decision
Each client has a contract in its config file. `ingest` applies it and reports what it found; rows it cannot trust are marked unknown and later filled with the forecast. A proof-of-concept reader (`naive_ingest`) is kept only to measure what skipping the contract costs.

## Consequences
Onboarding a retailer is mostly writing one YAML file and reading the report with their data team. In the simulation, skipping the contract costs more than any modelling choice.
