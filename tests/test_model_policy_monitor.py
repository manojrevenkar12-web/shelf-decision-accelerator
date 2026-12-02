from __future__ import annotations

import numpy as np
from scipy import stats

from sda.core.settings import settings
from sda.core.stats import worse_paired
from sda.forecast.model import Forecaster, conditional_mean, unconstrain
from sda.monitor.monitor import Monitor
from sda.policy.policies import critical_ratio, nb_quantile, newsvendor, to_packs

from .conftest import onboard


def test_conditional_mean_matches_simulation() -> None:
    g = np.random.default_rng(0)
    mu, k = 6.0, 3.0
    draws = g.negative_binomial(k, k / (k + mu), 400_000)
    for sold in (0, 4, 9):
        want = draws[draws >= sold].mean()
        got = conditional_mean(np.array([float(sold)]), np.array([mu]), np.array([k]))[0]
        assert abs(got - want) < 0.05
    assert conditional_mean(np.array([0.0]), np.array([mu]), np.array([k]))[0] == np.float64(mu)


def test_unconstrain_only_touches_sold_out_days() -> None:
    sales = np.array([[3.0, 5.0, 2.0]])
    stock = np.array([[1.0, 0.0, 4.0]])
    mu = np.array([[4.0, 4.0, 4.0]])
    out = unconstrain(sales, stock, mu, np.array([2.0]))
    assert out[0, 0] == 3 and out[0, 2] == 2 and out[0, 1] > 5


def test_negative_binomial_quantiles_and_packs() -> None:
    q = nb_quantile(np.array([10.0, 10.0]), np.array([30.0, 30.0]), np.array([0.5, 0.95]))
    assert q[0] < q[1]
    assert abs(q[1] - stats.nbinom.ppf(0.95, 5, 1 / 3)) < 1e-9
    assert (to_packs(np.array([1.0, 4.0, 13.0]), np.array([6, 6, 6])) == [0, 6, 12]).all()
    assert (to_packs(np.array([1.0]), np.array([6]), at_least=np.array([2.0])) == [6]).all()


def test_forecaster_and_newsvendor_on_a_small_world(grocer) -> None:  # type: ignore[no-untyped-def]
    w, led = grocer
    obs = onboard(w, led)
    params = {**settings().engine["model"], "n_estimators": 40, "train_weeks": 30}
    f = Forecaster(params, horizon=4).fit(w, obs.sales, obs.stock, w.history_days - 56)
    f.calibrate(w, obs.sales, obs.stock, [w.history_days - 50, w.history_days - 43], floor=0.8)
    mu = f.predict(w, obs.sales, obs.stock, w.history_days - 1)
    assert mu.shape == (w.n, 4) and np.isfinite(mu).all() and (mu >= 0).all()
    assert f.k is not None and (f.k >= 0.8).all()
    cr = critical_ratio(w, 1, 0.25, "critical_ratio", 1.5)
    assert ((cr >= 0.5) & (cr <= 0.99)).all()
    q = newsvendor(w, mu[:, :1], f.k[w.category], np.full(w.n, 1e6), cr)
    assert (q == 0).all(), "no order when the shelf is already full"
    q = newsvendor(w, mu[:, :1], f.k[w.category], np.zeros(w.n), cr)
    assert (q % w.pack == 0).all() and (q >= mu[:, 0]).all()


def test_monitor_finds_a_store_drop_and_stays_quiet_otherwise() -> None:
    g = np.random.default_rng(1)
    store = np.repeat(np.arange(3), 50)
    mon = Monitor(3, window=14, sigmas=3.5, min_expected=150, act=True)
    fc = np.full(150, 5.0)
    for t in range(60):
        actual = g.poisson(fc * np.where((store == 1) & (t >= 30), 0.6, 1.0)).astype(float)
        mon.update(t, store, fc * mon.factor[store], actual, fc + fc**2 / 20)
    hits = [a for a in mon.alerts if a["store"] == 1]
    assert hits and 30 <= hits[0]["day"] <= 40
    assert not [a for a in mon.alerts if a["store"] != 1]
    assert 0.5 < mon.factor[1] < 0.75


def test_paired_test_flags_only_real_regressions() -> None:
    g = np.random.default_rng(2)
    assert worse_paired(g.normal(0.5, 1, 300), 0.05)[0]
    assert not worse_paired(g.normal(-0.2, 1, 300), 0.05)[0]
