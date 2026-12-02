"""Shelf simulation: deliveries arrive, customers buy oldest first, fresh stock expires, orders go out.

All series of one retailer move together as numpy arrays. A policy is called at the end of every
order day and returns units to order; they arrive `lead` days later at the start of the day.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from sda.world.sim import World


@dataclass
class Shelf:
    batches: np.ndarray  # (S, B) units on hand by age in days; last bucket holds non-expiring stock
    pipe: np.ndarray  # (S, lead) units arriving in 1..lead days

    def copy(self) -> Shelf:
        return Shelf(self.batches.copy(), self.pipe.copy())

    @property
    def on_hand(self) -> np.ndarray:
        return self.batches.sum(axis=1)

    @property
    def position(self) -> np.ndarray:
        return self.on_hand + self.pipe.sum(axis=1)


@dataclass
class Ledger:
    """What happened on each day, per series."""

    sales: np.ndarray
    lost: np.ndarray
    waste: np.ndarray
    closing: np.ndarray
    received: np.ndarray
    ordered: np.ndarray

    @classmethod
    def empty(cls, n: int, days: int) -> Ledger:
        z = lambda: np.zeros((n, days), dtype=np.float64)  # noqa: E731
        return cls(z(), z(), z(), z(), z(), z())


Policy = Callable[[int, Shelf, Ledger], np.ndarray]
Observe = Callable[[int, Ledger], None]


def buckets(w: World) -> int:
    return int(max(1, w.shelf_life.max()))


def initial_shelf(w: World) -> Shelf:
    """Opening stock: a week of the buyer's planned rate for ranged products."""
    b = np.zeros((w.n, buckets(w)))
    ranged = w.launch == 0
    b[ranged, 0] = np.ceil(w.planned_rate[ranged] * 7)
    return Shelf(b, np.zeros((w.n, w.lead)))


def run(
    w: World, shelf: Shelf, ledger: Ledger, start: int, stop: int, policy: Policy, observe: Observe | None = None
) -> Shelf:
    """Advance days [start, stop). Mutates `ledger`; returns the shelf at the end."""
    sh = shelf.copy()
    life = w.shelf_life
    perish = life > 0
    rows = np.arange(w.n)
    order_days = set(w.order_days)
    B = sh.batches.shape[1]
    for t in range(start, stop):
        # morning delivery
        arrive = sh.pipe[:, 0].copy()
        sh.pipe[:, :-1] = sh.pipe[:, 1:]
        sh.pipe[:, -1] = 0
        sh.batches[:, 0] += arrive
        ledger.received[:, t] = arrive
        # customers, oldest stock first
        want = w.demand[:, t].astype(np.float64) if w.trading[t] else np.zeros(w.n)
        left = want.copy()
        for b in range(B - 1, -1, -1):
            take = np.minimum(left, sh.batches[:, b])
            sh.batches[:, b] -= take
            left -= take
        ledger.sales[:, t] = want - left
        ledger.lost[:, t] = left
        # expiry at close: a unit received on day d can be sold on days d .. d + life - 1
        waste = np.zeros(w.n)
        idx = np.clip(life - 1, 0, B - 1)
        waste[perish] = sh.batches[rows[perish], idx[perish]]
        sh.batches[rows[perish], idx[perish]] = 0
        ledger.waste[:, t] = waste
        # age the stock; non-expiring stock collects in the last bucket
        if B > 1:
            last = sh.batches[:, -1].copy()
            sh.batches[:, 1:] = sh.batches[:, :-1]
            sh.batches[:, 0] = 0
            sh.batches[~perish, -1] += last[~perish]
        ledger.closing[:, t] = sh.on_hand
        if observe is not None:
            observe(t, ledger)
        # order at close of business
        if w.dates[t].weekday() in order_days and t + 1 < w.days:
            q = np.maximum(policy(t, sh, ledger), 0)
            q[t + w.lead < w.launch] = 0
            sh.pipe[:, w.lead - 1] += q
            ledger.ordered[:, t] = q
    return sh


def protection_days(w: World, t: int) -> int:
    """Days the order placed at close of day t must cover: until the next order's delivery."""
    wd = w.dates[t].weekday()
    r = next(r for r in range(1, 8) if (wd + r) % 7 in w.order_days)
    return r + w.lead - 1
