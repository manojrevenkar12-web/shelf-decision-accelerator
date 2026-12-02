from __future__ import annotations

import numpy as np

from sda.policy.inventory import Ledger, Shelf, protection_days, run
from sda.world.sim import build

from .conftest import SMALL


def test_world_truth_is_consistent() -> None:
    w = build("northfield-grocer", 5, SMALL)
    assert w.demand.min() >= 0
    assert (w.mean[:, ~w.trading] == 0).all(), "closed on Christmas Day"
    pre = w.launch[:, None] > np.arange(w.days)[None, :]
    assert (w.demand[pre] == 0).all(), "no demand before launch"
    on = w.promo & (w.mean > 0)
    s = np.flatnonzero(on.any(1))[0]
    days = np.arange(w.days)
    near = (days > 60) & (w.mean[s] > 0)
    assert w.mean[s, on[s] & near].mean() > w.mean[s, ~w.promo[s] & near].mean()


def test_shock_moves_one_store() -> None:
    w = build("northfield-grocer", 5, SMALL)
    sh = w.shocks[0]
    m = w.store == sh["store"]
    before = w.mean[m, sh["day"] - 1]
    after = w.mean[m, sh["day"]]
    ratio = after[before > 0] / before[before > 0]
    assert np.allclose(ratio.mean(), sh["factor"], rtol=0.35)


def test_stock_is_conserved_and_fresh_stock_expires() -> None:
    w = build("northfield-grocer", 6, SMALL)
    led = Ledger.empty(w.n, w.days)
    sh = Shelf(np.zeros((w.n, 7)), np.zeros((w.n, w.lead)))

    def flood(t: int, shelf: Shelf, ledger: Ledger) -> np.ndarray:
        return np.full(w.n, 40.0)

    end = run(w, sh, led, 0, 120, flood)
    received = led.received[:, :120].sum(1)
    out = led.sales[:, :120].sum(1) + led.waste[:, :120].sum(1)
    assert np.allclose(received, out + end.on_hand)
    perish = w.shelf_life > 0
    assert led.waste[perish].sum() > 0
    assert led.waste[~perish].sum() == 0
    assert (led.sales <= w.demand).all()


def test_protection_days_follow_the_order_calendar() -> None:
    g = build("northfield-grocer", 1, SMALL)
    sat = next(t for t in range(14) if g.dates[t].weekday() == 5)
    assert protection_days(g, sat) == 2  # no Sunday order: Saturday covers Sunday and Monday
    assert protection_days(g, sat - 1) == 1
    h = build("harbour-home", 1, SMALL)
    mon = next(t for t in range(14) if h.dates[t].weekday() == 0)
    assert protection_days(h, mon) == 7 + 5 - 1
