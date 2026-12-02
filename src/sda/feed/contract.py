"""Data contract: turn one retailer's export into clean daily sales and stock, and say what was wrong.

The contract for a client lives in its YAML file. It maps columns, parses dates and prices,
drops resent rows, keeps refunds out of demand, converts cases to units, quarantines quantities
that cannot be right (fractions of an item), and tells a feed outage from a day with no sales.

`naive_ingest` is what a quick proof of concept does with the same file: rename columns and sum.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from sda.world.sim import World


class ContractError(ValueError):
    """The batch cannot be read at all, e.g. a required column is missing."""


@dataclass
class Obs:
    """What the accelerator knows about each store-product-day. NaN means unknown."""

    sales: np.ndarray  # (S, T)
    stock: np.ndarray  # (S, T) closing stock in units
    quarantined: np.ndarray  # (S, T) bool

    @classmethod
    def empty(cls, n: int, days: int) -> Obs:
        return cls(np.full((n, days), np.nan), np.full((n, days), np.nan), np.zeros((n, days), dtype=bool))

    def copy(self) -> Obs:
        return Obs(self.sales.copy(), self.stock.copy(), self.quarantined.copy())

    def censored(self) -> np.ndarray:
        """Days the shelf ended empty: sales are a lower bound on demand."""
        return self.stock <= 0


@dataclass
class Report:
    rows_in: int = 0
    duplicate_rows: int = 0
    refund_rows: int = 0
    case_rows_converted: int = 0
    bad_dates: int = 0
    unknown_keys: int = 0
    quarantined_cells: int = 0
    outage_cells: int = 0
    schema_errors: list[str] = field(default_factory=list)

    def add(self, other: Report) -> None:
        for k, v in other.__dict__.items():
            if isinstance(v, int):
                setattr(self, k, getattr(self, k) + v)
            else:
                getattr(self, k).extend(v)

    def as_dict(self) -> dict[str, object]:
        return dict(self.__dict__)


def _index(w: World, df: pd.DataFrame, cols: dict[str, str], dates: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    s_map = {k: i for i, k in enumerate(w.store_ids())}
    p_map = {k: i for i, k in enumerate(w.product_ids())}
    s = df[cols["store"]].map(s_map).to_numpy(dtype=float)
    p = df[cols["product"]].map(p_map).to_numpy(dtype=float)
    day = ((dates - w.dates[0]).dt.days).to_numpy(dtype=float)
    ok = np.isfinite(s) & np.isfinite(p) & np.isfinite(day)
    series = np.where(ok, s * int(w.cfg["products"]) + p, -1).astype(int)
    return series, np.where(ok, day, -1).astype(int)


def ingest(w: World, raw: pd.DataFrame, obs: Obs, start: int, stop: int) -> Report:
    """Apply the client's contract to rows for days [start, stop); write into `obs`."""
    spec = w.cfg["contract"]
    cols = {k: v for k, v in spec["columns"].items() if v}
    rep = Report(rows_in=len(raw))
    missing = [v for v in cols.values() if v not in raw.columns]
    if missing:
        rep.schema_errors.append(f"missing columns: {', '.join(missing)}")
        raise ContractError(rep.schema_errors[-1])
    df = raw
    dup = df.duplicated(subset=[cols["line_id"]])
    rep.duplicate_rows = int(dup.sum())
    df = df[~dup]
    dates = pd.to_datetime(df[cols["date"]].astype(str), format=spec["date_format"], errors="coerce")
    rep.bad_dates = int(dates.isna().sum())
    series, day = _index(w, df, cols, dates)
    rep.unknown_keys = int(((series < 0) & dates.notna().to_numpy()).sum())
    qty = pd.to_numeric(df[cols["quantity"]], errors="coerce").to_numpy(dtype=float)
    stock = pd.to_numeric(df[cols["stock"]], errors="coerce").to_numpy(dtype=float)
    keep = (series >= 0) & (day >= start) & (day < stop)
    refunds = qty < 0
    rep.refund_rows = int((refunds & keep).sum())
    units = spec.get("units")
    factor = np.ones(len(df))
    if units and cols.get("unit"):
        u = df[cols["unit"]].astype(str).to_numpy()
        is_case = u == "CS"
        factor[is_case] = w.pack[np.clip(series, 0, None)][is_case]
        rep.case_rows_converted = int((is_case & keep).sum())
    # cases arrive rounded to two decimals; snap converted rows to whole units within that error
    tol = np.where(factor > 1, 0.006 * factor, 1e-6)
    qty = qty * factor
    stock = stock * factor
    snap = (factor > 1) & (np.abs(qty - np.round(qty)) <= tol)
    qty = np.where(snap, np.round(qty), qty)
    stock = np.where(factor > 1, np.round(stock), stock)
    # a whole-unit item cannot sell a fraction: the row's unit is wrong
    bad = keep & ~refunds & (np.abs(qty - np.round(qty)) > tol)
    sell = keep & ~refunds
    n_days = stop - start
    sl = slice(start, stop)
    sales = np.zeros((w.n, n_days))
    np.add.at(sales, (series[sell], day[sell] - start), qty[sell])
    seen = np.zeros((w.n, n_days), dtype=bool)
    seen[series[sell], day[sell] - start] = True
    clos = np.full((w.n, n_days), np.nan)
    clos[series[sell], day[sell] - start] = stock[sell]
    quar = np.zeros((w.n, n_days), dtype=bool)
    quar[series[bad], day[bad] - start] = True
    rep.quarantined_cells = int(quar.sum())
    ranged = (np.arange(start, stop)[None, :] >= w.launch[:, None]) & w.trading[sl][None, :]
    gaps = ranged & ~seen
    if spec.get("missing_rows") == "unknown":
        sales[gaps] = np.nan
        rep.outage_cells = int(gaps.sum())
    sales[~ranged] = np.nan
    sales[quar] = np.nan
    clos[quar] = np.nan
    obs.sales[:, sl] = sales
    obs.stock[:, sl] = clos
    obs.quarantined[:, sl] = quar
    return rep


def naive_ingest(w: World, raw: pd.DataFrame, obs: Obs, start: int, stop: int) -> None:
    """Rename and sum: no dedupe, refunds netted, units ignored, missing rows read as zero."""
    cols = w.cfg["contract"]["columns"]
    df = raw
    dates = pd.to_datetime(df[cols["date"]].astype(str), format=w.cfg["contract"]["date_format"], errors="coerce")
    series, day = _index(w, df, cols, dates)
    qty = pd.to_numeric(df[cols["quantity"]], errors="coerce").fillna(0).to_numpy(dtype=float)
    stock = pd.to_numeric(df[cols["stock"]], errors="coerce").to_numpy(dtype=float)
    keep = (series >= 0) & (day >= start) & (day < stop)
    n_days = stop - start
    sales = np.zeros((w.n, n_days))
    np.add.at(sales, (series[keep], day[keep] - start), qty[keep])
    clos = np.full((w.n, n_days), np.nan)
    clos[series[keep], day[keep] - start] = stock[keep]
    ranged = (np.arange(start, stop)[None, :] >= w.launch[:, None]) & w.trading[start:stop][None, :]
    sales = np.maximum(sales, 0)
    sales[~ranged] = np.nan
    obs.sales[:, start:stop] = sales
    obs.stock[:, start:stop] = clos
