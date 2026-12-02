"""Store-level forecast monitor: notices when a store's demand moved and corrects for it.

Every day it compares what was forecast for each store with what sold on shelves that did not run
empty. When the gap over the last `window` days is more than `sigmas` standard errors (using the
forecast's own spread), it raises an alert and scales that store's forecasts by the observed ratio
until the next retrain.
"""

from __future__ import annotations

from typing import Any

import numpy as np


class Monitor:
    def __init__(self, n_stores: int, window: int, sigmas: float, min_expected: float, act: bool) -> None:
        self.factor = np.ones(n_stores)
        self.window, self.sigmas, self.min_expected, self.act = window, sigmas, min_expected, act
        self.E = np.zeros((window, n_stores))
        self.obs = np.zeros((window, n_stores))
        self.V = np.zeros((window, n_stores))
        self.i = 0
        self.alerts: list[dict[str, Any]] = []

    def update(self, t: int, store: np.ndarray, fc: np.ndarray, actual: np.ndarray, var: np.ndarray) -> None:
        ok = np.isfinite(fc) & np.isfinite(actual)
        n = len(self.factor)
        slot = self.i % self.window
        self.E[slot] = np.bincount(store[ok], weights=fc[ok], minlength=n)
        self.obs[slot] = np.bincount(store[ok], weights=actual[ok], minlength=n)
        self.V[slot] = np.bincount(store[ok], weights=var[ok], minlength=n)
        self.i += 1
        exp, seen, var_ = self.E.sum(0), self.obs.sum(0), self.V.sum(0)
        z = (seen - exp) / np.sqrt(np.maximum(var_, 1e-9))
        hit = (exp >= self.min_expected) & (np.abs(z) > self.sigmas)
        for s in np.flatnonzero(hit):
            ratio = float(seen[s] / exp[s])
            self.alerts.append(
                {"day": t, "store": int(s), "ratio": round(ratio, 3), "z": round(float(z[s]), 1), "acted": self.act}
            )
            if self.act:
                self.factor[s] *= ratio
            self.E[:, s] = self.obs[:, s] = self.V[:, s] = 0.0
