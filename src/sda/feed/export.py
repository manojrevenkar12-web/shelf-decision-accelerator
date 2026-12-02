"""The retailer's daily sales export, in its own format and with its own mistakes.

Each client's file differs (column names, date format, units, price scale), and each has quirks
the client did not mention: files sent twice, refunds as negative rows, one supplier reported in
cases, feed outages, and, in the live weeks, a silent unit change.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from sda.core.rng import rng
from sda.policy.inventory import Ledger
from sda.world.sim import World


def case_products(w: World) -> np.ndarray:
    """Products whose supplier reports quantities in cases (harbour-home)."""
    share = float(w.cfg.get("quirks", {}).get("case_supplier_share", 0.0))
    n = int(w.cfg["products"])
    return rng(w.seed, "case-supplier", w.client).random(n) < share


def export(w: World, led: Ledger, start: int, stop: int) -> pd.DataFrame:
    """Rows for trading days in [start, stop) for every ranged store-product."""
    q = w.cfg.get("quirks", {})
    fmt = w.cfg["contract"]["date_format"]
    stores, products = np.array(w.store_ids()), np.array(w.product_ids())
    cases = case_products(w)[w.product]
    unit_change = q.get("live_unit_change")
    change_cat = w.categories.index(unit_change["category"]) if unit_change else -1
    change_day = w.history_days + int(unit_change["day"]) if unit_change else 10**9
    frames = []
    for t in range(start, stop):
        if not w.trading[t]:
            continue
        g = rng(w.seed, "export", w.client, t)
        live = np.flatnonzero(w.launch <= t)
        qty = led.sales[live, t].astype(float)
        stock = led.closing[live, t].astype(float)
        unit = np.full(len(live), "EA", dtype=object)
        if cases.any():
            m = cases[live]
            qty[m] = np.round(qty[m] / w.pack[live][m], 2)
            stock[m] = np.round(stock[m] / w.pack[live][m], 2)
            unit[m] = "CS"
        if t >= change_day:
            m = w.category[live] == change_cat
            qty[m] = np.round(qty[m] / w.pack[live][m], 2)
            stock[m] = np.round(stock[m] / w.pack[live][m], 2)
        price = w.base_price[live] * (1 - w.discount[live, t])
        promo = w.promo[live, t]
        line = np.array([f"{t:04d}{i:05d}" for i in live])
        df = pd.DataFrame(
            {
                "store": stores[w.store[live]],
                "product": products[w.product[live]],
                "qty": qty,
                "unit": unit,
                "price": price,
                "promo": promo,
                "stock": stock,
                "line_id": line,
            }
        )
        if q.get("return_rate"):
            # refunds of earlier purchases arrive as their own negative rows
            r = g.binomial(led.sales[live, t].astype(int), float(q["return_rate"]))
            ret = df.loc[r > 0].copy()
            ret["qty"] = -r[r > 0].astype(float)
            ret["line_id"] = ret["line_id"] + "R"
            df = pd.concat([df, ret])
        if q.get("outage_rate"):
            down = g.random(int(w.cfg["stores"])) < float(q["outage_rate"])
            df = df[~np.isin(df["store"].to_numpy(), stores[down])]
        if q.get("duplicate_day_rate"):
            dup = g.random(int(w.cfg["stores"])) < float(q["duplicate_day_rate"])
            again = df[np.isin(df["store"].to_numpy(), stores[dup])]
            df = pd.concat([df, again])
        df["date"] = w.dates[t].strftime(fmt)
        frames.append(df)
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    return _format(out, w)


def _format(df: pd.DataFrame, w: World) -> pd.DataFrame:
    c = w.cfg["contract"]
    cols = c["columns"]
    if df.empty:
        return pd.DataFrame(columns=[v for v in cols.values() if v])
    scale = float(c.get("price_scale", 1.0))
    out = pd.DataFrame()
    out[cols["store"]] = df["store"].to_numpy()
    out[cols["product"]] = df["product"].to_numpy()
    out[cols["date"]] = df["date"].to_numpy()
    out[cols["quantity"]] = df["qty"].to_numpy()
    if cols.get("unit"):
        out[cols["unit"]] = df["unit"].to_numpy()
    out[cols["price"]] = np.round(df["price"].to_numpy() / scale, 2)
    true_flag = c["promo_true"][0]
    false_flag = {"1": "0", "Y": "N", "true": "false", "True": "False"}[true_flag]
    out[cols["promo"]] = np.where(df["promo"].to_numpy(), true_flag, false_flag)
    out[cols["stock"]] = df["stock"].to_numpy()
    out[cols["line_id"]] = df["line_id"].to_numpy()
    return out
