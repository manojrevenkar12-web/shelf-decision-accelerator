"""One seed, one retailer: replay history, onboard the export, train, run every design live.

Every design starts the live weeks from the same shelf and faces the same customers, so
differences come from the decisions, not from luck.
"""

from __future__ import annotations

import dataclasses
import time
from dataclasses import dataclass
from typing import Any

import numpy as np

from sda.core.stats import worse_paired
from sda.engagement import Engagement, copy_ledger
from sda.feed.contract import Report, ingest, naive_ingest
from sda.feed.export import export
from sda.forecast.model import conditional_mean
from sda.monitor.monitor import Monitor
from sda.policy.inventory import Ledger, Shelf, protection_days, run
from sda.policy.policies import critical_ratio, newsvendor, point
from sda.world.sim import World


@dataclass(frozen=True)
class Design:
    name: str
    model: str = "main"
    mode: str = "newsvendor"  # or "point"
    contract: bool = True
    monitor: bool = True
    service: str | float = "tuned"
    lead_extra: int = 0


DESIGNS = [
    Design("status_quo"),
    Design("naive_ml", mode="point", monitor=False),
    Design("accelerator"),
    Design("no_contract", model="no_contract", contract=False),
    Design("no_censoring_fix", model="no_censoring_fix"),
    Design("no_promo_features", model="no_promo"),
    Design("no_monitoring", monitor=False),
]
WHAT_IF = [
    Design("service_formula", service="critical_ratio"),
    Design("service_95", service=0.95),
    Design("service_99", service=0.99),
    Design("lead_plus_1", lead_extra=1),
]


def _with_lead(w: World, extra: int) -> World:
    if not extra:
        return w
    return dataclasses.replace(w, cfg={**w.cfg, "lead_time_days": w.lead + extra})


def metrics(w: World, led: Ledger, rate: float, lost_mult: float) -> dict[str, Any]:
    H, T = w.history_days, w.days
    sl = slice(H, T)
    dem, sales, lost = w.demand[:, sl], led.sales[:, sl], led.lost[:, sl]
    waste, closing = led.waste[:, sl], led.closing[:, sl]
    days = np.arange(H, T)
    ranged = (days[None, :] >= w.launch[:, None]) & w.trading[sl][None, :] & (dem >= 0)
    lost_m = lost * w.margin[:, None] * lost_mult
    waste_c = waste * w.cost[:, None]
    hold_c = closing * w.cost[:, None] * rate / 365.0
    cost = lost_m + waste_c + hold_c
    weeks = (T - H) // 7
    n_st = int(w.cfg["stores"])
    by_store_day = np.zeros((n_st, T - H))
    np.add.at(by_store_day, w.store, cost)
    store_week = by_store_day[:, : weeks * 7].reshape(n_st, weeks, 7).sum(2)
    week_cost = cost[:, : weeks * 7].reshape(w.n, weeks, 7).sum((0, 2))
    week_lost = lost_m[:, : weeks * 7].reshape(w.n, weeks, 7).sum((0, 2))
    week_waste = waste_c[:, : weeks * 7].reshape(w.n, weeks, 7).sum((0, 2))
    return {
        "demand": float(dem.sum()),
        "sales": float(sales.sum()),
        "fill_rate": float(sales.sum() / max(dem.sum(), 1)),
        "availability": float(((lost == 0) & ranged).sum() / max(ranged.sum(), 1)),
        "lost_sales_cost": float(lost_m.sum()),
        "waste_cost": float(waste_c.sum()),
        "holding_cost": float(hold_c.sum()),
        "total_cost": float(cost.sum()),
        "gross_margin": float((sales * w.margin[:, None]).sum()),
        "stock_value": float((closing * w.cost[:, None]).sum(0).mean()),
        "units_wasted": float(waste.sum()),
        "orders": int((led.ordered[:, sl] > 0).sum()),
        "store_week_cost": store_week.round(2).tolist(),
        "week_cost": week_cost.round(2).tolist(),
        "week_lost": week_lost.round(2).tolist(),
        "week_waste": week_waste.round(2).tolist(),
    }


def run_client(client: str, seed: int, what_if: bool = True) -> dict[str, Any]:
    clock = time.time()
    eng = Engagement(client, seed)
    e, w, H, T = eng.e, eng.w, eng.H, eng.T
    rate, lost_mult = eng.rate, eng.lost_mult
    led, shelf_h, obs = eng.ledger, eng.shelf, eng.obs
    base = eng.base

    models = {
        "main": eng.fit(),
        "no_censoring_fix": eng.fit(unconstrained=False),
        "no_promo": eng.fit(promo=False),
        "no_contract": eng.fit(pipe="naive"),
    }
    candidates = {}
    for rc, spec in e["release_candidates"].items():
        change = dict(spec["change"])
        fix = bool(change.pop("censoring_fix", True))
        candidates[rc] = eng.fit({**base, **change}, unconstrained=fix)
        models[rc] = candidates[rc]
    tuned = {
        name: eng.tune_service(f, "naive" if name == "no_contract" else "contract") for name, (f, _) in models.items()
    }
    fit_seconds = round(time.time() - clock, 1)

    # 3. live weeks
    results: dict[str, Any] = {}
    stories: dict[str, Any] = {}

    def live(d: Design) -> None:
        wd = _with_lead(w, d.lead_extra)
        L = copy_ledger(led)
        sh = Shelf(shelf_h.batches.copy(), shelf_h.pipe.copy())
        if d.lead_extra:
            sh.pipe = np.hstack([sh.pipe, np.zeros((w.n, d.lead_extra))])
        if d.name == "status_quo":
            run(wd, sh, L, H, T, eng.buyer_rule(wd))
            results[d.name] = metrics(wd, L, rate, lost_mult)
            stories[d.name] = {"ledger": L, "fc": None}
            return
        f, _ = models[d.model]
        assert f.k is not None
        pipe = "contract" if d.contract else "naive"
        o = obs[pipe].copy()
        feat = eng.features_input(f, pipe).copy()
        mcfg = e["monitor"]
        mon = Monitor(
            int(w.cfg["stores"]),
            int(mcfg["window_days"]),
            float(mcfg["sigmas"]),
            float(mcfg["min_expected"]),
            d.monitor,
        )
        fc_day = np.full((w.n, T), np.nan)
        k_series = f.k[w.category]
        live_report = Report()

        def observe(t: int, ledger: Ledger) -> None:
            raw_t = export(wd, ledger, t, t + 1)
            if d.contract:
                live_report.add(ingest(wd, raw_t, o, t, t + 1))
            else:
                naive_ingest(wd, raw_t, o, t, t + 1)
            col = o.sales[:, t].copy()
            mu = fc_day[:, t]
            if f.unconstrained:
                cen = (o.stock[:, t] <= 0) & np.isfinite(col) & np.isfinite(mu)
                col[cen] = conditional_mean(col[cen], mu[cen], k_series[cen])
            q = o.quarantined[:, t]
            actual = col.copy()
            actual[q] = np.nan
            col[q] = mu[q]  # a quarantined day is filled with what we forecast for it
            feat[:, t] = col
            mon.update(t, w.store, mu, actual, mu + mu**2 / k_series)

        def policy(t: int, shelf: Shelf, ledger: Ledger) -> np.ndarray:
            P = protection_days(wd, t)
            mu = f.predict(wd, feat, o.stock, t)[:, :P] * mon.factor[w.store][:, None]
            stop = min(t + 1 + P, T)
            fc_day[:, t + 1 : stop] = mu[:, : stop - t - 1]
            if d.mode == "point":
                return point(wd, mu, shelf.position, float(e["naive_ml"]["safety_factor"]))
            service = tuned[d.model]["series"] if d.service == "tuned" else d.service
            cr = critical_ratio(wd, P, rate, service, lost_mult)
            return newsvendor(wd, mu, k_series, shelf.position, cr)

        run(wd, sh, L, H, T, policy, observe)
        m = metrics(wd, L, rate, lost_mult)
        dem = w.demand[:, H:].astype(float)
        fc = fc_day[:, H:]
        ok = np.isfinite(fc) & (dem >= 0) & w.trading[H:][None, :]
        m["wape"] = float(np.abs(fc[ok] - dem[ok]).sum() / max(dem[ok].sum(), 1))
        m["bias"] = float(fc[ok].sum() / max(dem[ok].sum(), 1) - 1)
        m["alerts"] = [{**a, "day": a["day"] - H} for a in mon.alerts]
        m["data"] = {
            "quarantined_cells": live_report.quarantined_cells,
            "first_quarantine_day": int(np.flatnonzero(o.quarantined[:, H:].any(0))[0])
            if o.quarantined[:, H:].any()
            else None,
        }
        results[d.name] = m
        stories[d.name] = {"ledger": L, "fc": fc_day}

    for d in DESIGNS:
        live(d)
    for rc in candidates:
        live(Design(rc, model=rc))
    if what_if:
        for d in WHAT_IF:
            live(d)

    # 4. release gate: verdicts use the calibration weeks only; truth is the live cost
    _, main_cal = models["main"]
    g = e["gate"]
    gates = []
    for rc, (_, cal) in candidates.items():
        worse, p = worse_paired(cal["abs_err"] - main_cal["abs_err"], float(g["alpha"]))
        bias = float(cal["sum_mu"].sum() / max(cal["sum_y"].sum(), 1) - 1)
        reasons = []
        if worse:
            reasons.append(f"larger errors on held-back weeks (p={p:.3f})")
        if abs(bias) > float(g["max_bias"]):
            reasons.append(f"forecasts {abs(bias):.0%} {'low' if bias < 0 else 'high'} on held-back weeks")
        ship = not reasons
        before, after = results["accelerator"]["total_cost"], results[rc]["total_cost"]
        better_or_same = after <= before * 1.01
        gates.append(
            {
                "id": rc,
                "title": e["release_candidates"][rc]["title"],
                "verdict": "ship" if ship else "block",
                "reasons": reasons,
                "p_value": round(p, 4),
                "bias": round(bias, 4),
                "live_cost_before": round(before, 2),
                "live_cost_after": round(after, 2),
                "right": ship == better_or_same,
            }
        )

    story = _story(w, stories)
    return {
        "client": client,
        "name": w.cfg["name"],
        "vertical": w.cfg["vertical"],
        "seed": seed,
        "stores": int(w.cfg["stores"]),
        "products": int(w.cfg["products"]),
        "series": w.n,
        "weeks": (T - H) // 7,
        "lead_time_days": w.lead,
        "onboarding": {**eng.onboarding.as_dict(), "config_lines": _config_lines(client)},
        "service_levels": tuned["main"]["by_category"],
        "shocks": [{**sh, "day": sh["day"] - H} for sh in w.shocks],
        "designs": results,
        "gates": gates,
        "fit_seconds": fit_seconds,
        "story": story,
    }


def _config_lines(client: str) -> int:
    from sda.core.settings import CONFIG

    text = (CONFIG / "clients" / f"{client}.yaml").read_text().splitlines()
    return sum(1 for x in text if x.strip() and not x.strip().startswith("#"))


def _story(w: World, stories: dict[str, Any]) -> dict[str, Any]:
    """One shelf to show the mechanics: the busiest product with a live promotion in the store that
    had a demand shock (or the first store). Chosen by rule, not for how well the accelerator did."""
    H = w.history_days
    store = w.shocks[0]["store"] if w.shocks else 0
    cand = np.flatnonzero((w.store == store) & w.promo[:, H:].any(1))
    if len(cand) == 0:
        cand = np.flatnonzero(w.store == store)
    s = int(cand[np.argmax(w.demand[cand, H:].sum(1))])

    def pack(name: str) -> dict[str, Any]:
        L: Ledger = stories[name]["ledger"]
        fc = stories[name]["fc"]
        return {
            "sales": L.sales[s, H:].tolist(),
            "lost": L.lost[s, H:].tolist(),
            "closing": L.closing[s, H:].tolist(),
            "received": L.received[s, H:].tolist(),
            "waste": L.waste[s, H:].tolist(),
            "forecast": None if fc is None else [None if not np.isfinite(x) else round(float(x), 2) for x in fc[s, H:]],
        }

    return {
        "store": w.store_ids()[w.store[s]],
        "product": w.product_ids()[w.product[s]],
        "category": w.categories[w.category[s]],
        "shelf_life": int(w.shelf_life[s]),
        "pack": int(w.pack[s]),
        "price": round(float(w.base_price[s]), 2),
        "dates": [d.strftime("%Y-%m-%d") for d in w.dates[H:]],
        "demand": w.demand[s, H:].tolist(),
        "promo": w.promo[s, H:].astype(int).tolist(),
        "status_quo": pack("status_quo"),
        "accelerator": pack("accelerator"),
    }
