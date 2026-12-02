"""How much to order. Forecasts are inputs; the decision is made here, in money.

- `status_quo`: the buyer's rule. Recent average sales times days of cover times an uplift, plus a
  flat push when a promotion is coming. It sees sales, not demand, so empty shelves teach it to
  order less.
- `point`: a typical proof of concept. ML mean forecast over the cover period plus 20%.
- `newsvendor`: order up to the quantile of demand over the cover period where the cost of one
  more unit (waste or holding) equals the cost of one fewer (a lost sale's margin).
"""

from __future__ import annotations

import numpy as np
from scipy import stats

from sda.policy.inventory import Ledger, Policy, Shelf, protection_days
from sda.world.sim import World


def to_packs(q: np.ndarray, pack: np.ndarray, at_least: np.ndarray | None = None) -> np.ndarray:
    """Round to whole cases: nearest case, but never below `at_least` units."""
    n = np.floor(np.maximum(q, 0) / pack + 0.5)
    if at_least is not None:
        n = np.maximum(n, np.ceil(np.maximum(at_least, 0) / pack))
    return n * pack


def status_quo(w: World, lookback: int, uplift: float) -> Policy:
    def policy(t: int, sh: Shelf, led: Ledger) -> np.ndarray:
        P = protection_days(w, t)
        a = max(0, t - lookback + 1)
        days = np.arange(a, t + 1)
        open_days = ((days[None, :] >= w.launch[:, None]) & w.trading[days][None, :]).sum(1)
        avg = led.sales[:, a : t + 1].sum(1) / np.maximum(open_days, 1)
        young = (t - w.launch) < lookback
        avg = np.where(young, w.planned_rate, avg)
        ahead = w.promo[:, t + 1 : t + P + 1].any(axis=1)
        target = avg * P * uplift * np.where(ahead, 1.5, 1.0)
        need = target - sh.position
        return np.ceil(np.maximum(need, 0) / w.pack) * w.pack

    return policy


def critical_ratio(
    w: World, P: int, holding_rate: float, service: str | float | np.ndarray, lost_mult: float
) -> np.ndarray:
    """Target probability of not running out. `service` is a number, a per-series array (tuned by
    replay), or "critical_ratio": cost of a lost sale against cost of one unit too many."""
    if isinstance(service, np.ndarray):
        return service
    if not isinstance(service, str):
        return np.full(w.n, float(service))
    under = w.margin * lost_mult
    holding = w.cost * holding_rate * max(P, 1) / 365.0
    # a unit left over is sold first next time; it is wasted only if it outlives its shelf life,
    # so the chance of wasting it grows with the share of the life this cover period uses
    life = np.maximum(w.shelf_life, 1)
    waste_risk = np.where(w.shelf_life > 0, np.minimum(1.0, P / life), 0.0)
    over = holding + w.cost * waste_risk
    return np.clip(under / (under + over), 0.5, 0.99)


def nb_quantile(mean: np.ndarray, var: np.ndarray, q: np.ndarray) -> np.ndarray:
    """Quantile of a negative binomial with this mean and variance (Poisson when var <= mean)."""
    out = np.zeros_like(mean)
    pos = mean > 1e-9
    over = pos & (var > mean * 1.0001)
    pois = pos & ~over
    out[pois] = stats.poisson.ppf(q[pois], mean[pois])
    n = mean[over] ** 2 / (var[over] - mean[over])
    p = mean[over] / var[over]
    out[over] = stats.nbinom.ppf(q[over], n, p)
    return out


def newsvendor(w: World, mu: np.ndarray, k_series: np.ndarray, position: np.ndarray, cr: np.ndarray) -> np.ndarray:
    """Units to order given mean daily demand `mu` (S, P) over the cover period."""
    M = mu.sum(1)
    V = (mu + mu**2 / k_series[:, None]).sum(1)
    S = nb_quantile(M, V, cr)
    # fresh stock arriving after `lead` days can only be sold for `shelf_life` days
    life = w.shelf_life
    usable = w.lead + life - 1
    tight = (life > 0) & (usable < mu.shape[1])
    if tight.any():
        cols = np.arange(mu.shape[1])[None, :] < usable[:, None]
        mu_u = np.where(cols, mu, 0.0)
        S_u = nb_quantile(mu_u.sum(1), (mu_u + mu_u**2 / k_series[:, None]).sum(1), cr)
        S = np.where(tight, np.minimum(S, S_u), S)
    return to_packs(S - position, w.pack, at_least=M - position)


def point(w: World, mu: np.ndarray, position: np.ndarray, safety: float) -> np.ndarray:
    target = mu.sum(1) * (1 + safety)
    return np.ceil(np.maximum(target - position, 0) / w.pack) * w.pack
