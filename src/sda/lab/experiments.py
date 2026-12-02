"""Run every retailer on a set of seeds and summarise. Dev seeds are for tuning; held-out seeds run once."""

from __future__ import annotations

import json
import sys
import time
from typing import Any

import numpy as np

from sda.core.settings import ROOT, config_hash, settings
from sda.core.stats import bootstrap_ci
from sda.lab.run import DESIGNS, WHAT_IF, run_client

MAIN = ["status_quo", "naive_ml", "accelerator"]


def _sum(runs: list[dict[str, Any]], design: str, key: str) -> float:
    return float(sum(r["designs"][design][key] for r in runs))


def summarise(runs: list[dict[str, Any]], split: str, seeds: list[int]) -> dict[str, Any]:
    store_weeks = sum(r["stores"] * r["weeks"] for r in runs)
    names = [d.name for d in DESIGNS]
    sq_cost = _sum(runs, "status_quo", "total_cost")

    def row(design: str, rs: list[dict[str, Any]]) -> dict[str, Any]:
        sw = sum(r["stores"] * r["weeks"] for r in rs)
        dem = sum(r["designs"][design]["demand"] for r in rs)
        sales = sum(r["designs"][design]["sales"] for r in rs)
        out = {
            "design": design,
            "cost_per_store_week": _sum(rs, design, "total_cost") / sw,
            "lost_per_store_week": _sum(rs, design, "lost_sales_cost") / sw,
            "waste_per_store_week": _sum(rs, design, "waste_cost") / sw,
            "holding_per_store_week": _sum(rs, design, "holding_cost") / sw,
            "fill_rate": sales / max(dem, 1),
            "availability": float(np.mean([r["designs"][design]["availability"] for r in rs])),
            "stock_value_per_store": _sum(rs, design, "stock_value") / sum(r["stores"] for r in rs),
        }
        if "wape" in rs[0]["designs"][design]:
            out["wape"] = float(np.mean([r["designs"][design]["wape"] for r in rs]))
            out["bias"] = float(np.mean([r["designs"][design]["bias"] for r in rs]))
        return out

    designs = [row(d, runs) for d in names]
    for d in designs:
        d["vs_status_quo"] = d["cost_per_store_week"] * store_weeks / sq_cost - 1

    # paired saving per store-week, accelerator vs status quo
    diffs = np.concatenate(
        [
            (
                np.array(r["designs"]["status_quo"]["store_week_cost"])
                - np.array(r["designs"]["accelerator"]["store_week_cost"])
            ).ravel()
            for r in runs
        ]
    )
    lo, hi = bootstrap_ci(diffs, seed=7)

    clients = sorted({r["client"] for r in runs})
    per_client = []
    for c in clients:
        rs = [r for r in runs if r["client"] == c]
        first = rs[0]
        per_client.append(
            {
                "client": c,
                "name": first["name"],
                "vertical": first["vertical"],
                "stores": first["stores"],
                "products": first["products"],
                "lead_time_days": first["lead_time_days"],
                "designs": {d: row(d, rs) for d in [*MAIN, "no_contract"]},
                "what_if": {d.name: row(d.name, rs) for d in [*WHAT_IF]} | {"accelerator": row("accelerator", rs)},
                "service_levels": first["service_levels"],
                "onboarding": first["onboarding"],
                "fit_seconds": float(np.mean([r["fit_seconds"] for r in rs])),
            }
        )

    gates = [{**g, "seed": r["seed"], "client": r["client"]} for r in runs for g in r["gates"]]

    shocks = []
    for r in runs:
        acc = r["designs"]["accelerator"]
        for sh in r["shocks"]:
            hits = [a for a in acc["alerts"] if a["store"] == sh["store"] and a["day"] >= sh["day"]]
            others = [a for a in acc["alerts"] if a["store"] != sh["store"]]
            shocks.append(
                {
                    "client": r["client"],
                    "seed": r["seed"],
                    "what": sh["what"],
                    "factor": sh["factor"],
                    "day": sh["day"],
                    "detected_after_days": (hits[0]["day"] - sh["day"]) if hits else None,
                    "other_alerts": len(others),
                    "cost_with": acc["total_cost"],
                    "cost_without": r["designs"]["no_monitoring"]["total_cost"],
                }
            )

    incidents = []
    for r in runs:
        q = r["designs"]["accelerator"]["data"]
        if q["quarantined_cells"]:
            incidents.append(
                {
                    "client": r["client"],
                    "seed": r["seed"],
                    "first_day": q["first_quarantine_day"],
                    "quarantined_cells": q["quarantined_cells"],
                    "cost_with_contract": r["designs"]["accelerator"]["total_cost"],
                    "cost_without_contract": r["designs"]["no_contract"]["total_cost"],
                }
            )

    weeks = len(runs[0]["designs"]["status_quo"]["week_cost"])
    weekly = []
    for i in range(weeks):
        sw = sum(r["stores"] for r in runs)
        weekly.append({"week": i + 1} | {d: sum(r["designs"][d]["week_cost"][i] for r in runs) / sw for d in MAIN})

    return {
        "split": split,
        "seeds": seeds,
        "config_hash": config_hash(),
        "generated": time.strftime("%Y-%m-%d"),
        "retailers": len(clients),
        "series": sum(r["series"] for r in runs if r["seed"] == seeds[0]),
        "store_weeks": store_weeks,
        "designs": designs,
        "saving_per_store_week": {"mean": float(diffs.mean()), "ci95": [lo, hi]},
        "clients": per_client,
        "gates": gates,
        "gate_accuracy": {"right": sum(g["right"] for g in gates), "total": len(gates)},
        "shocks": shocks,
        "incidents": incidents,
        "weekly": weekly,
        "stories": {r["client"]: r["story"] for r in runs if r["seed"] == seeds[0]},
    }


def run_split(split: str, budget_seconds: float | None = None) -> dict[str, Any] | None:
    """Run every (seed, retailer) of a split. Each finished pair is saved, so an interrupted run
    resumes where it stopped. Returns the summary once all pairs exist, else None."""
    seeds = [int(x) for x in settings().engine["seeds"][split]]
    parts = ROOT / "results" / "parts" / split
    parts.mkdir(parents=True, exist_ok=True)
    start = time.time()
    runs = []
    for seed in seeds:
        for client in settings().clients:
            f = parts / f"{seed}-{client}.json"
            if not f.exists():
                if budget_seconds is not None and time.time() - start > budget_seconds:
                    print(f"stopping before seed {seed} {client}; run again to continue", file=sys.stderr)
                    return None
                t = time.time()
                f.write_text(json.dumps(run_client(client, seed), default=float))
                print(f"seed {seed} {client}: {time.time() - t:.0f}s", file=sys.stderr, flush=True)
            runs.append(json.loads(f.read_text()))
    out = summarise(runs, split, seeds)
    (ROOT / "results" / f"{split}.json").write_text(json.dumps(out, indent=1, default=float))
    return out
