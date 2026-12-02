"""Small statistics helpers used by the release gate and the reports."""

from __future__ import annotations

import numpy as np
from scipy import stats


def worse_paired(diff: np.ndarray, alpha: float) -> tuple[bool, float]:
    """One-sided Wilcoxon signed-rank test: is the candidate's loss higher than the baseline's?

    `diff` is candidate minus baseline, one value per series. Ties (zero differences) are dropped.
    """
    d = diff[np.isfinite(diff) & (diff != 0)]
    if len(d) < 10:
        return False, 1.0
    p = float(stats.wilcoxon(d, alternative="greater").pvalue)
    return p < alpha, p


def bootstrap_ci(x: np.ndarray, seed: int, n: int = 2000, level: float = 0.95) -> tuple[float, float]:
    """Percentile bootstrap interval for the mean of x."""
    g = np.random.default_rng(seed)
    idx = g.integers(0, len(x), size=(n, len(x)))
    means = x[idx].mean(axis=1)
    lo, hi = np.quantile(means, [(1 - level) / 2, 1 - (1 - level) / 2])
    return float(lo), float(hi)
