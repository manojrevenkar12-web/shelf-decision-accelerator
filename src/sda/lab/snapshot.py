"""Dashboard data: the held-out summary, trimmed to what the UI shows."""

from __future__ import annotations

import json

from sda.core.settings import ROOT


def write_snapshot(split: str = "heldout") -> None:
    r = json.loads((ROOT / "results" / f"{split}.json").read_text())
    snap = {k: r[k] for k in ("split", "seeds", "config_hash", "generated", "retailers", "series", "store_weeks")}
    snap["designs"] = r["designs"]
    snap["saving"] = r["saving_per_store_week"]
    snap["clients"] = r["clients"]
    snap["gates"] = r["gates"]
    snap["gate_accuracy"] = r["gate_accuracy"]
    snap["shocks"] = r["shocks"]
    snap["incidents"] = r["incidents"]
    snap["weekly"] = r["weekly"]
    snap["stories"] = r["stories"]
    out = ROOT / "ui" / "public" / "snapshot.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snap, separators=(",", ":"), default=float))
