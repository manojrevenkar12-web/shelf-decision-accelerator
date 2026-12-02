from __future__ import annotations

import pytest

from sda.feed.contract import Obs, ingest
from sda.feed.export import export
from sda.policy.inventory import Ledger, initial_shelf, run
from sda.policy.policies import status_quo
from sda.world.sim import World, build

SMALL = {"stores": 2, "products": 10}


def history(client: str, seed: int = 3) -> tuple[World, Ledger]:
    w = build(client, seed, SMALL)
    led = Ledger.empty(w.n, w.days)
    run(w, initial_shelf(w), led, 0, w.history_days, status_quo(w, 28, 1.25))
    return w, led


@pytest.fixture(scope="session")
def grocer() -> tuple[World, Ledger]:
    return history("northfield-grocer")


@pytest.fixture(scope="session")
def home() -> tuple[World, Ledger]:
    return history("harbour-home")


@pytest.fixture(scope="session")
def beauty() -> tuple[World, Ledger]:
    return history("verde-beauty")


def onboard(w: World, led: Ledger) -> Obs:
    obs = Obs.empty(w.n, w.days)
    ingest(w, export(w, led, 0, w.history_days), obs, 0, w.history_days)
    return obs
