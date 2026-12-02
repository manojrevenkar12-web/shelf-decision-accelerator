from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from sda.feed.contract import ContractError, Obs, ingest, naive_ingest
from sda.feed.export import case_products, export
from sda.policy.inventory import Ledger
from sda.world.sim import World

from .conftest import onboard


def _known(w: World, obs: Obs, led: Ledger) -> None:
    H = w.history_days
    m = np.isfinite(obs.sales[:, :H])
    assert m.sum() > 0
    assert np.allclose(obs.sales[:, :H][m], led.sales[:, :H][m])
    assert np.allclose(obs.stock[:, :H][m], led.closing[:, :H][m])


def test_contract_recovers_true_sales_for_every_client(grocer, home, beauty) -> None:  # type: ignore[no-untyped-def]
    for w, led in (grocer, home, beauty):
        _known(w, onboard(w, led), led)


def test_grocer_resent_files_and_refunds(grocer) -> None:  # type: ignore[no-untyped-def]
    w, led = grocer
    raw = export(w, led, 0, w.history_days)
    rep = ingest(w, raw, Obs.empty(w.n, w.days), 0, w.history_days)
    assert rep.duplicate_rows > 0 and rep.refund_rows > 0
    naive = Obs.empty(w.n, w.days)
    naive_ingest(w, raw, naive, 0, w.history_days)
    diff = np.nan_to_num(naive.sales[:, : w.history_days]) - led.sales[:, : w.history_days]
    assert diff.max() > 0 and diff.min() < 0, "naive reading double counts resent days and nets refunds"


def test_cases_are_converted_and_outages_are_unknown(home, beauty) -> None:  # type: ignore[no-untyped-def]
    w, led = home
    assert case_products(w).any()
    raw = export(w, led, 0, w.history_days)
    rep = ingest(w, raw, Obs.empty(w.n, w.days), 0, w.history_days)
    assert rep.case_rows_converted > 0 and rep.quarantined_cells == 0
    wb, ledb = beauty
    rep_b = ingest(wb, export(wb, ledb, 0, wb.history_days), Obs.empty(wb.n, wb.days), 0, wb.history_days)
    assert rep_b.outage_cells > 0


def test_silent_unit_change_is_quarantined(grocer) -> None:  # type: ignore[no-untyped-def]
    w, led = grocer
    led2 = Ledger(*(x.copy() for x in (led.sales, led.lost, led.waste, led.closing, led.received, led.ordered)))
    day = w.history_days + 50
    led2.sales[:, day] = 7  # 7 units cannot be a whole number of 6-packs
    obs = Obs.empty(w.n, w.days)
    rep = ingest(w, export(w, led2, day, day + 1), obs, day, day + 1)
    bakery = w.category == w.categories.index("bakery")
    assert rep.quarantined_cells == int(bakery.sum())
    assert obs.quarantined[bakery, day].all() and np.isnan(obs.sales[bakery, day]).all()
    assert not obs.quarantined[~bakery, day].any()


def test_missing_column_is_rejected(grocer) -> None:  # type: ignore[no-untyped-def]
    w, led = grocer
    raw = export(w, led, 0, 5).drop(columns=["SOH"])
    with pytest.raises(ContractError):
        ingest(w, raw, Obs.empty(w.n, w.days), 0, 5)
    assert isinstance(raw, pd.DataFrame)
