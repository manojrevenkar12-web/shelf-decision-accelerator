"""One retailer engagement: onboard the export, learn demand, choose service levels.

This is the reusable part of the accelerator. The same class runs inside the experiments and in
the nightly pipeline job; a new retailer only needs its own `config/clients/<name>.yaml`.
"""

from __future__ import annotations

import dataclasses
from typing import Any

import numpy as np

from sda.core.settings import settings
from sda.feed.contract import Obs, Report, ingest, naive_ingest
from sda.feed.export import export
from sda.forecast.model import Forecaster, unconstrain
from sda.policy.inventory import Ledger, Shelf, initial_shelf, protection_days, run
from sda.policy.policies import Policy, newsvendor, status_quo
from sda.world.sim import World, build


def copy_ledger(led: Ledger) -> Ledger:
    return Ledger(*(getattr(led, f.name).copy() for f in dataclasses.fields(led)))


class Engagement:
    """History, onboarding and models for one retailer and one simulated world (`seed`)."""

    def __init__(self, client: str, seed: int) -> None:
        e = settings().engine
        self.e = e
        self.rate = float(e["costs"]["holding_rate_per_year"])
        self.lost_mult = float(e["costs"]["lost_sale_multiplier"])
        self.w: World = build(client, seed)
        w = self.w
        self.H, self.T = w.history_days, w.days
        # the retailer ran the buyer's rule; we receive their export of it
        self.ledger = Ledger.empty(w.n, self.T)
        self.shelf = run(w, initial_shelf(w), self.ledger, 0, self.H, self.buyer_rule())
        raw = export(w, self.ledger, 0, self.H)
        self.obs = {"contract": Obs.empty(w.n, self.T), "naive": Obs.empty(w.n, self.T)}
        self.onboarding: Report = ingest(w, raw, self.obs["contract"], 0, self.H)
        naive_ingest(w, raw, self.obs["naive"], 0, self.H)
        self.base = dict(e["model"])
        self.horizon = int(self.base["horizon_days"])
        self.cutoff = self.H - int(e["gate"]["backtest_weeks"]) * 7
        self.cal_origins = list(range(self.cutoff, self.H - self.horizon, 7))
        self.floor = float(e["policy"]["min_dispersion"])
        self._demand: dict[tuple[str, bool], np.ndarray] = {}
        self._models: dict[tuple[Any, ...], tuple[Forecaster, dict[str, Any]]] = {}

    def buyer_rule(self, w: World | None = None) -> Policy:
        q = self.e["status_quo"]
        return status_quo(w or self.w, int(q["lookback_days"]), float(q["uplift"]))

    def demand_history(self, pipe: str = "contract", promo: bool = True) -> np.ndarray:
        """Sales with sold-out days unconstrained, using a first-pass model trained on raw sales."""
        key = (pipe, promo)
        if key not in self._demand:
            w, o = self.w, self.obs[pipe]
            p1 = Forecaster(self.base, use_promo=promo, unconstrained=False, horizon=self.horizon)
            p1.fit(w, o.sales, o.stock, self.cutoff)
            p1.calibrate(
                w, o.sales, o.stock, self.cal_origins, self.floor, eval_sales=np.where(o.stock > 0, o.sales, np.nan)
            )
            assert p1.k is not None
            first = max(29, self.cutoff - int(self.base["train_weeks"]) * 7 - 100)
            mu = p1.one_day_ahead(w, o.sales, o.stock, range(first, self.H))
            self._demand[key] = unconstrain(o.sales, o.stock, mu, p1.k[w.category])
        return self._demand[key]

    def features_input(self, f: Forecaster, pipe: str) -> np.ndarray:
        return self.demand_history(pipe, f.use_promo) if f.unconstrained else self.obs[pipe].sales

    def fit(
        self,
        params: dict[str, Any] | None = None,
        promo: bool = True,
        unconstrained: bool = True,
        pipe: str = "contract",
    ) -> tuple[Forecaster, dict[str, Any]]:
        """Train up to the calibration window; calibrate the spread and score it on that window."""
        params = params or self.base
        key = (tuple(sorted(params.items())), promo, unconstrained, pipe)
        if key not in self._models:
            o = self.obs[pipe]
            f = Forecaster(params, use_promo=promo, unconstrained=unconstrained, horizon=self.horizon)
            feat = self.features_input(f, pipe)
            f.fit(self.w, feat, o.stock, self.cutoff)
            cal = f.calibrate(self.w, feat, o.stock, self.cal_origins, self.floor, eval_sales=self.demand_history())
            self._models[key] = (f, cal)
        return self._models[key]

    def tune_service(self, f: Forecaster, pipe: str = "contract") -> dict[str, Any]:
        """Replay the held-back weeks under each service level; keep the cheapest per category.

        The replay uses only what the retailer has: its own sales with sold-out days unconstrained.
        """
        w, o, H, cutoff = self.w, self.obs[pipe], self.H, self.cutoff
        feat = self.features_input(f, pipe)
        proxy = np.rint(np.nan_to_num(self.demand_history(), nan=0.0)).astype(np.int32)
        wr = dataclasses.replace(w, demand=proxy)
        led_r = Ledger.empty(w.n, self.T)
        shelf_c = run(w, initial_shelf(w), led_r, 0, cutoff, self.buyer_rule())
        mus: dict[int, np.ndarray] = {}
        assert f.k is not None
        k_s = f.k[w.category]
        levels = [float(x) for x in self.e["policy"]["service_levels"]]
        cost = np.zeros((len(levels), len(w.categories)))
        sl = slice(cutoff, H)
        for i, lv in enumerate(levels):
            L = copy_ledger(led_r)

            def pol(t: int, shelf: Shelf, ledger: Ledger, lv: float = lv) -> np.ndarray:
                if t not in mus:
                    mus[t] = f.predict(w, feat, o.stock, t)
                P = protection_days(w, t)
                return newsvendor(w, mus[t][:, :P], k_s, shelf.position, np.full(w.n, lv))

            run(wr, Shelf(shelf_c.batches.copy(), shelf_c.pipe.copy()), L, cutoff, H, pol)
            c = (
                L.lost[:, sl] * (w.margin * self.lost_mult)[:, None]
                + L.waste[:, sl] * w.cost[:, None]
                + L.closing[:, sl] * (w.cost * self.rate / 365.0)[:, None]
            ).sum(1)
            cost[i] = np.bincount(w.category, weights=c, minlength=len(w.categories))
        per_cat = np.array([levels[b] for b in cost.argmin(0)])
        return {"series": per_cat[w.category], "by_category": dict(zip(w.categories, per_cat.tolist(), strict=True))}
