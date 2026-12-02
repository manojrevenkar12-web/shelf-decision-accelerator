"""Nightly job for one retailer: onboard, train, choose service levels, plan tomorrow's orders.

Writes `artifacts/<client>/plan.parquet` (one row per store-product), the model file and a
small `meta.json`. The API serves these; nothing in the API trains or decides.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from sda.core.settings import ROOT, config_hash
from sda.engagement import Engagement
from sda.policy.inventory import protection_days
from sda.policy.policies import critical_ratio, newsvendor


def artifacts_dir() -> Path:
    return Path(os.environ.get("SDA_ARTIFACTS") or ROOT / "artifacts")


def plan(client: str, seed: int = 1, out: Path | None = None) -> dict[str, Any]:
    clock = time.time()
    eng = Engagement(client, seed)
    w = eng.w
    f, cal = eng.fit()
    tuned = eng.tune_service(f)
    assert f.k is not None and f.model is not None
    t = eng.H - 1
    while w.dates[t].weekday() not in w.order_days:
        t -= 1
    P = protection_days(w, t)
    feat = eng.features_input(f, "contract")
    mu = f.predict(w, feat, eng.obs["contract"].stock, t)[:, :P]
    k_s = f.k[w.category]
    cr = critical_ratio(w, P, eng.rate, tuned["series"], eng.lost_mult)
    shelf = eng.shelf
    qty = newsvendor(w, mu, k_s, shelf.position, cr)
    df = pd.DataFrame(
        {
            "store": np.array(w.store_ids())[w.store],
            "product": np.array(w.product_ids())[w.product],
            "category": np.array(w.categories)[w.category],
            "order_date": w.dates[t].strftime("%Y-%m-%d"),
            "cover_days": P,
            "on_hand": shelf.on_hand,
            "on_order": shelf.pipe.sum(1),
            "forecast_units": mu.sum(1).round(2),
            "service_level": cr,
            "order_units": qty,
            "order_cases": (qty / w.pack).astype(int),
            "promo_in_cover": w.promo[:, t + 1 : t + P + 1].any(1),
        }
    )
    d = (out or artifacts_dir()) / client
    d.mkdir(parents=True, exist_ok=True)
    df.to_parquet(d / "plan.parquet", index=False)
    f.model.booster_.save_model(str(d / "model.txt"))
    meta = {
        "client": client,
        "seed": seed,
        "config_hash": config_hash(),
        "order_date": w.dates[t].strftime("%Y-%m-%d"),
        "rows": len(df),
        "order_lines": int((qty > 0).sum()),
        "onboarding": eng.onboarding.as_dict(),
        "service_levels": tuned["by_category"],
        "calibration_wape": float(cal["abs_err"].sum() / max(cal["sum_y"].sum(), 1)),
        "seconds": round(time.time() - clock, 1),
    }
    (d / "meta.json").write_text(json.dumps(meta, indent=1))
    return meta
