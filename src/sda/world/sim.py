"""A retailer's world with its own ground truth: what customers wanted, not only what was sold.

True daily demand per store and product is negative binomial around a mean that moves with the
weekday, the season, holidays, promotions (and the dip after them), launches, and store-level
shocks during the live weeks. Sales are what the shelf allowed; the inventory simulation decides
those. Nothing here is fitted to a real retailer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from sda.core.rng import rng
from sda.core.settings import settings


@dataclass
class World:
    client: str
    cfg: dict[str, Any]
    seed: int
    dates: pd.DatetimeIndex
    history_days: int
    live_days: int
    # series = store x product, flattened store-major
    store: np.ndarray
    product: np.ndarray
    category: np.ndarray  # category index per series
    categories: list[str]
    cost: np.ndarray  # per series, unit cost
    base_price: np.ndarray
    shelf_life: np.ndarray  # days a unit can be sold; 0 = does not expire
    pack: np.ndarray
    planned_rate: np.ndarray  # buyer's launch estimate of daily sales
    launch: np.ndarray  # first ranged day per series
    trading: np.ndarray  # (T,) store-wide trading calendar
    promo: np.ndarray  # (S, T) bool, known in advance
    discount: np.ndarray  # (S, T)
    event: np.ndarray  # (T,) holiday window id, 0 = none, known in advance
    mean: np.ndarray  # (S, T) true expected demand
    demand: np.ndarray  # (S, T) realised demand
    shocks: list[dict[str, Any]] = field(default_factory=list)

    @property
    def n(self) -> int:
        return len(self.store)

    @property
    def days(self) -> int:
        return len(self.dates)

    @property
    def price(self) -> np.ndarray:
        return self.base_price[:, None] * (1 - self.discount)

    @property
    def margin(self) -> np.ndarray:
        return self.base_price - self.cost

    @property
    def order_days(self) -> list[int]:
        return list(self.cfg["order_days"])

    @property
    def lead(self) -> int:
        return int(self.cfg["lead_time_days"])

    def store_ids(self) -> list[str]:
        return [f"{self.client[:2].upper()}{i + 1:03d}" for i in range(int(self.cfg["stores"]))]

    def product_ids(self) -> list[str]:
        return [f"{self.client[:2].upper()}-{i + 10001}" for i in range(int(self.cfg["products"]))]


def _holiday_factor(doy: np.ndarray, windows: dict[str, list[float]]) -> tuple[np.ndarray, np.ndarray]:
    f = np.ones(len(doy))
    ev = np.zeros(len(doy), dtype=np.int16)
    for i, (_, (a, b, m)) in enumerate(windows.items(), start=1):
        on = (doy >= a) & (doy <= b)
        f[on] *= m
        ev[on] = i
    return f, ev


def _promos(g: np.random.Generator, days: int, rate: float) -> tuple[np.ndarray, np.ndarray]:
    on = np.zeros(days, dtype=bool)
    disc = np.zeros(days)
    t = int(g.integers(0, 30))
    while t < days:
        length = int(g.choice([7, 14]))
        if g.random() < rate * length / 7 * 0.5:
            d = float(np.round(g.uniform(0.15, 0.4), 2))
            on[t : t + length] = True
            disc[t : t + length] = d
            t += length + int(g.integers(14, 35))
        else:
            t += 7
    return on, disc


def build(client: str, seed: int, overrides: dict[str, Any] | None = None) -> World:
    """Simulate a client's world. `overrides` replaces client settings (tests use small stores/products)."""
    s = settings()
    w, c = s.world, {**s.clients[client], **(overrides or {})}
    vertical = c["vertical"]
    H, L = int(w["history_days"]), int(w["live_days"])
    T = H + L
    dates = pd.date_range(w["start_date"], periods=T, freq="D")
    doy = dates.dayofyear.to_numpy()
    wd = dates.weekday.to_numpy()
    n_st, n_pr = int(c["stores"]), int(c["products"])

    g = rng(seed, "world", client)
    cats = list(c["categories"])
    shares = np.array([c["categories"][k]["share"] for k in cats])
    pcat = np.sort(g.choice(len(cats), size=n_pr, p=shares / shares.sum()))

    def per_product(fieldname: str, log: bool = False) -> np.ndarray:
        lo = np.array([c["categories"][cats[k]][fieldname][0] for k in pcat], dtype=float)
        hi = np.array([c["categories"][cats[k]][fieldname][1] for k in pcat], dtype=float)
        if log:
            return np.exp(g.uniform(np.log(lo), np.log(hi)))
        return g.uniform(lo, hi)

    p_base = per_product("base", log=True)
    p_cost = np.round(per_product("cost"), 2)
    p_margin = np.array([c["categories"][cats[k]]["margin"] for k in pcat]) * g.uniform(0.85, 1.15, n_pr)
    p_price = np.round(p_cost / (1 - p_margin), 2)
    p_life = np.array([c["categories"][cats[k]]["shelf_life"] for k in pcat], dtype=int)
    p_pack = np.array([c["categories"][cats[k]]["pack"] for k in pcat], dtype=int)
    p_elast = per_product("elasticity")
    p_rate = np.array([c["categories"][cats[k]]["promo_rate"] for k in pcat])
    p_amp = g.uniform(0.0, 0.3, n_pr)
    p_phase = g.uniform(0, 365, n_pr)
    p_trend = g.normal(0, 0.12, n_pr)  # change over two years, log scale
    p_launch = np.zeros(n_pr, dtype=int)
    launched = g.random(n_pr) < float(w["launch_share"])
    p_launch[launched] = g.integers(60, H - 60, launched.sum())
    p_planned = p_base * np.exp(g.normal(0, 0.4, n_pr))  # buyer's guess, before any sales

    st_mult = np.exp(g.normal(0, 0.3, n_st))

    promo_p = np.zeros((n_pr, T), dtype=bool)
    disc_p = np.zeros((n_pr, T))
    for i in range(n_pr):
        promo_p[i], disc_p[i] = _promos(rng(seed, "promo", client, i), T, float(p_rate[i]))
        promo_p[i, : p_launch[i] + 14] = False
        disc_p[i, : p_launch[i] + 14] = 0.0

    weekday = np.array(w["weekday_profile"][vertical])[wd]
    hol, event = _holiday_factor(doy, w["holidays"][vertical])
    trading = ~((dates.month == 12) & (dates.day == 25))
    t_frac = np.arange(T) / T

    # product-level mean before store effects
    season = 1 + p_amp[:, None] * np.cos(2 * np.pi * (doy[None, :] - p_phase[:, None]) / 365.25)
    trend = np.exp(p_trend[:, None] * t_frac[None, :])
    uplift = np.where(promo_p, (1 - disc_p) ** (-p_elast[:, None]), 1.0)
    ended = np.zeros_like(promo_p)
    ended[:, 1:] = promo_p[:, :-1] & ~promo_p[:, 1:]
    dip = np.ones((n_pr, T))
    for lag in range(7):
        shifted = np.zeros_like(ended)
        shifted[:, lag:] = ended[:, : T - lag]
        dip[shifted & ~promo_p] = 0.85
    ramp = np.clip((np.arange(T)[None, :] - p_launch[:, None] + 1) / 28.0, 0, 1)
    prod_mean = p_base[:, None] * season * trend * uplift * dip * ramp * weekday[None, :] * hol[None, :]
    prod_mean[:, ~trading] = 0.0

    store = np.repeat(np.arange(n_st), n_pr)
    product = np.tile(np.arange(n_pr), n_st)
    mean = prod_mean[product] * st_mult[store][:, None]

    shocks = []
    for sh in w["shocks"]:
        if sh["vertical"] != vertical:
            continue
        hit = int(rng(seed, "shock", client).integers(0, n_st))
        day = H + int(sh["day"])
        mean[store == hit, day:] *= float(sh["factor"])
        shocks.append({"store": hit, "day": day, "factor": float(sh["factor"]), "what": sh["what"]})

    k = float(c["dispersion"])
    gd = rng(seed, "demand", client)
    lam = gd.gamma(k, np.maximum(mean, 1e-12) / k)
    demand = gd.poisson(lam).astype(np.int32)
    demand[mean == 0] = 0

    return World(
        client=client,
        cfg=c,
        seed=seed,
        dates=dates,
        history_days=H,
        live_days=L,
        store=store,
        product=product,
        category=pcat[product],
        categories=cats,
        cost=p_cost[product],
        base_price=p_price[product],
        shelf_life=p_life[product],
        pack=p_pack[product],
        planned_rate=p_planned[product] * st_mult[store],
        launch=p_launch[product],
        trading=np.asarray(trading),
        promo=promo_p[product],
        discount=disc_p[product],
        event=event,
        mean=mean,
        demand=demand,
        shocks=shocks,
    )
