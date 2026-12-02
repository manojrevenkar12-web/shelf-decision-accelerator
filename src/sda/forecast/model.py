"""Demand forecast per store-product-day, with a spread the order policy can use.

One LightGBM model per retailer (client data is never pooled). It predicts mean daily demand for
the next `horizon` days from what is known at the close of an order day: recent sales, last
year's sales, promotions and holidays already planned, and the product's age and price.

Two things make it a demand forecast rather than a sales forecast:
- days the shelf ended empty are unconstrained: their sales are only a lower bound, so they are
  replaced by the expected demand given that demand was at least what sold (a first-pass model
  supplies the distribution). Simply dropping those days would keep only the quiet days and
  teach the model that demand is lower than it is.
- the spread is calibrated per category on weeks the model never trained on.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import lightgbm as lgb
import numpy as np
from scipy import stats

from sda.world.sim import World

CATEGORICAL = ["store", "product", "category", "wd", "event"]


def _promo_age(w: World) -> np.ndarray:
    """Days since the last promotion day (0 while on promotion), capped at 60."""
    out = np.full(w.promo.shape, 60, dtype=np.int16)
    last = np.full(w.n, -1000)
    for t in range(w.days):
        last = np.where(w.promo[:, t], t, last)
        out[:, t] = np.minimum(t - last, 60)
    return out


_CACHE: dict[int, np.ndarray] = {}


def promo_age(w: World) -> np.ndarray:
    k = id(w)
    if k not in _CACHE:
        _CACHE.clear()
        _CACHE[k] = _promo_age(w)
    return _CACHE[k]


def conditional_mean(sold: np.ndarray, mu: np.ndarray, k: np.ndarray) -> np.ndarray:
    """E[D | D >= sold] for D ~ negative binomial(mean mu, shape k), elementwise."""
    sold = np.maximum(np.round(sold), 0)
    mu = np.maximum(mu, 1e-6)
    p = k / (k + mu)
    below = np.zeros_like(mu)  # sum_{d < sold} d * pmf(d)
    mass = np.zeros_like(mu)  # P(D < sold)
    top = int(sold.max()) if len(sold) else 0
    for d in range(top):
        active = sold > d
        if not active.any():
            break
        pm = stats.nbinom.pmf(d, k[active], p[active])
        below[active] += d * pm
        mass[active] += pm
    tail = np.maximum(1 - mass, 1e-12)
    out = (mu - below) / tail
    return np.maximum(np.where(tail < 1e-6, sold, out), sold)


def unconstrain(sales: np.ndarray, stock: np.ndarray, mu: np.ndarray, k_series: np.ndarray) -> np.ndarray:
    """Replace sales on days the shelf ended empty with expected demand given demand >= sales."""
    out = sales.copy()
    cen = (stock <= 0) & np.isfinite(sales) & np.isfinite(mu)
    if cen.any():
        rows = np.nonzero(cen)[0]
        out[cen] = conditional_mean(sales[cen], mu[cen], k_series[rows])
    return out


def _nanmean(a: np.ndarray, axis: int) -> np.ndarray:
    n = np.isfinite(a).sum(axis=axis)
    s = np.nansum(a, axis=axis)
    return np.where(n > 0, s / np.maximum(n, 1), np.nan)


def features(
    w: World, sales: np.ndarray, stock: np.ndarray, t: int, horizon: int, use_promo: bool
) -> tuple[np.ndarray, list[str], np.ndarray]:
    """Feature rows for every series and every target day t+1 .. t+horizon (series-major)."""
    S = w.n
    h = np.arange(1, horizon + 1)
    d = np.minimum(t + h, w.days - 1)
    cols: dict[str, np.ndarray] = {}

    def rep(x: np.ndarray) -> np.ndarray:  # per-series -> per-row
        return np.repeat(x, horizon)

    def tile(x: np.ndarray) -> np.ndarray:  # per-horizon -> per-row
        return np.tile(x, S)

    cols["h"] = tile(h)
    cols["wd"] = tile(w.dates[d].weekday.to_numpy())
    doy = w.dates[d].dayofyear.to_numpy()
    cols["doy_s"] = tile(np.sin(2 * np.pi * doy / 365.25))
    cols["doy_c"] = tile(np.cos(2 * np.pi * doy / 365.25))
    cols["event"] = tile(w.event[d])
    if use_promo:
        cols["promo"] = w.promo[:, d].reshape(-1).astype(float)
        cols["discount"] = w.discount[:, d].reshape(-1)
        cols["promo_age"] = promo_age(w)[:, d].reshape(-1).astype(float)
        cols["promo_now"] = rep(w.promo[:, t].astype(float))
    for k in range(1, 5):
        d0 = d - 7 * np.ceil(h / 7).astype(int) - 7 * (k - 1)
        d0c = np.clip(d0, 0, None)
        v = sales[:, d0c]
        v[:, d0 < 0] = np.nan
        cols[f"lag_sw{k}"] = v.reshape(-1)
    for win in (7, 28, 91):
        a = max(0, t - win + 1)
        cols[f"roll{win}"] = rep(_nanmean(sales[:, a : t + 1], axis=1))
    ly = np.stack([sales[:, np.clip(d - o, 0, None)] for o in (371, 364, 357)], axis=0)
    for i, o in enumerate((371, 364, 357)):
        ly[i][:, d - o < 0] = np.nan
    cols["last_year"] = _nanmean(ly, axis=0).reshape(-1)
    a = max(0, t - 27)
    st = stock[:, a : t + 1]
    known = np.isfinite(st)
    cols["instock28"] = rep(np.where(known.sum(1) > 0, ((st > 0) & known).sum(1) / np.maximum(known.sum(1), 1), np.nan))
    cols["age"] = rep(np.clip(t - w.launch, -30, 400).astype(float))
    cols["planned"] = rep(w.planned_rate)
    cols["price"] = rep(w.base_price)
    cols["store"] = rep(w.store)
    cols["product"] = rep(w.product)
    cols["category"] = rep(w.category)
    names = list(cols)
    X = np.column_stack([cols[c].astype(np.float32) for c in names])
    return X, names, np.tile(d, S)


@dataclass
class Forecaster:
    params: dict[str, Any]
    use_promo: bool = True
    unconstrained: bool = True
    horizon: int = 12
    model: lgb.LGBMRegressor | None = None
    names: list[str] = field(default_factory=list)
    k: np.ndarray | None = None  # negative-binomial k per category

    def _rows(
        self, w: World, sales: np.ndarray, stock: np.ndarray, origins: list[int]
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        Xs, ys, ss, ds = [], [], [], []
        S = w.n
        for t in origins:
            X, self.names, d = features(w, sales, stock, t, self.horizon, self.use_promo)
            s = np.repeat(np.arange(S), self.horizon)
            y = sales[s, d]
            ok = np.isfinite(y) & w.trading[d] & (d >= w.launch[s]) & (d > t)
            Xs.append(X[ok])
            ys.append(y[ok])
            ss.append(s[ok])
            ds.append(d[ok])
        return np.vstack(Xs), np.concatenate(ys), np.concatenate(ss), np.concatenate(ds)

    def fit(self, w: World, sales: np.ndarray, stock: np.ndarray, cutoff: int) -> Forecaster:
        p = self.params
        first = max(0, cutoff - int(p["train_weeks"]) * 7)
        origins = list(range(cutoff - self.horizon - 1, first + 28, -int(p["origin_every_days"])))[::-1]
        X, y, _, _ = self._rows(w, sales, stock, origins)
        self.model = lgb.LGBMRegressor(
            objective=p["objective"],
            tweedie_variance_power=float(p["tweedie_variance_power"]),
            n_estimators=int(p["n_estimators"]),
            learning_rate=float(p["learning_rate"]),
            num_leaves=int(p["num_leaves"]),
            min_child_samples=int(p["min_data_in_leaf"]),
            subsample=0.8,
            subsample_freq=1,
            colsample_bytree=0.8,
            n_jobs=2,
            random_state=7,
            verbose=-1,
        )
        cat = [self.names.index(c) for c in CATEGORICAL if c in self.names]
        self.model.fit(X, y, categorical_feature=cat)
        return self

    def one_day_ahead(self, w: World, sales: np.ndarray, stock: np.ndarray, days: range) -> np.ndarray:
        """For each day d in `days`, the forecast made at close of d-1 for d. Shape (S, T)."""
        assert self.model is not None
        out = np.full(sales.shape, np.nan)
        for d in days:
            X, _, _ = features(w, sales, stock, d - 1, 1, self.use_promo)
            out[:, d] = np.maximum(np.asarray(self.model.predict(X)), 0.0)
        return out

    def predict(self, w: World, sales: np.ndarray, stock: np.ndarray, t: int) -> np.ndarray:
        """Mean demand, shape (S, horizon), for days t+1 .. t+horizon."""
        assert self.model is not None
        X, _, d = features(w, sales, stock, t, self.horizon, self.use_promo)
        mu = np.asarray(self.model.predict(X)).reshape(w.n, self.horizon)
        d2 = d.reshape(w.n, self.horizon)
        mu[~w.trading[d2]] = 0.0
        mu[d2 < w.launch[:, None]] = 0.0
        return np.maximum(mu, 0.0)

    def calibrate(
        self,
        w: World,
        sales: np.ndarray,
        stock: np.ndarray,
        origins: list[int],
        floor: float,
        eval_sales: np.ndarray | None = None,
    ) -> dict[str, Any]:
        """Fit the spread per category on unseen weeks; return per-series errors for the release gate.

        `eval_sales` are the targets (sales on days the shelf did not run empty), so models that
        learn from different inputs are judged against the same truth.
        """
        target = sales if eval_sales is None else eval_sales
        S = w.n
        ys, mus, ss = [], [], []
        for t in origins:
            mu = self.predict(w, sales, stock, t).reshape(-1)
            s = np.repeat(np.arange(S), self.horizon)
            d = np.minimum(t + np.tile(np.arange(1, self.horizon + 1), S), w.days - 1)
            y = target[s, d]
            ok = np.isfinite(y) & w.trading[d] & (d >= w.launch[s])
            ys.append(y[ok])
            mus.append(mu[ok])
            ss.append(s[ok])
        y, mu, s = np.concatenate(ys), np.concatenate(mus), np.concatenate(ss)
        cat = w.category[s]
        k = np.zeros(len(w.categories))
        for c in range(len(w.categories)):
            m = cat == c
            if m.sum() < 50:
                k[c] = floor
                continue
            inv = (np.mean((y[m] - mu[m]) ** 2) - np.mean(mu[m])) / max(np.mean(mu[m] ** 2), 1e-9)
            k[c] = max(floor, 1.0 / max(inv, 1e-3))
        self.k = k
        abs_err = np.bincount(s, weights=np.abs(y - mu), minlength=S)
        tot_y = np.bincount(s, weights=y, minlength=S)
        tot_mu = np.bincount(s, weights=mu, minlength=S)
        return {"abs_err": abs_err, "sum_y": tot_y, "sum_mu": tot_mu}
