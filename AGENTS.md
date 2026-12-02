# AGENTS.md

Guidance for anyone, human or agent, changing this repository.

## Invariants

1. **One retailer, one config file.** Everything client-specific (column names, date format, units, quirks, order days, lead time, cost settings) lives in `config/clients/<client>.yaml`. Code never branches on a client name.
2. **The contract runs before anything learns.** Exports go through `sda.feed.contract.ingest`. Rows it cannot trust are quarantined (unknown), never guessed. A feed outage is unknown, not zero sales.
3. **Sales are not demand.** On days the shelf ended empty, sales are a lower bound. Models learn from unconstrained history (`sda.forecast.model.unconstrain`); never drop those days, which would keep only the quiet ones.
4. **Decide in money.** Orders come from `sda.policy.policies.newsvendor` with service levels chosen by replaying held-back weeks (`Engagement.tune_service`). A forecast metric alone never decides a release.
5. **Client data is never pooled.** One model per retailer; one namespace, bucket, key and role per retailer in `deploy/`.
6. **Model changes are gated.** A candidate must not be worse on held-back weeks (paired Wilcoxon on per-series error) and must stay within the bias limit.
7. **Settings live in `config/`.** Changing anything there invalidates the held-out lock.
8. **Held-out seeds run once.** `sda heldout` refuses to overwrite a locked run. Tune on dev seeds only.
9. **Reports are generated.** README results and `ui/public/snapshot.json` come from `sda report` and `sda snapshot`.

## Commands

| Task | Command |
|---|---|
| Install | `pip install -e ".[dev]"` |
| Lint, types, tests | `ruff check src tests scripts && mypy && pytest -q` |
| Dev experiments | `sda dev` |
| Held-out lock | `python scripts/lock.py --check` |
| README / dashboard data | `sda report`, `sda snapshot` |
| Check a client's export | `sda onboard <client>` |
| Nightly plan | `sda plan <client>` |
| API | `sda serve` (port 8870) |
| Dashboard | `cd ui && npm ci && npm test && npm run dev` |

## Conventions

- Python 3.12+, ruff (120 columns), mypy on `src/sda`.
- Randomness only through `sda.core.rng.rng` with string keys.
- Arrays are (series, day); series are store-major (`store * products + product`).
- UI: tokens in `ui/src/theme`, one folder per feature, loading, error and empty states everywhere, reduced motion respected.
