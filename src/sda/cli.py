"""Command line: `sda dev`, `sda heldout`, `sda report`, `sda snapshot`, `sda onboard`, `sda plan`, `sda serve`."""

from __future__ import annotations

import argparse
import json
import sys

from sda.core.settings import ROOT, settings


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="sda", description="Shelf decision accelerator")
    sub = p.add_subparsers(dest="cmd", required=True)
    dv = sub.add_parser("dev", help="run the dev seeds (for tuning)")
    dv.add_argument("--budget", type=float, default=None, help="stop starting new runs after this many seconds")
    h = sub.add_parser("heldout", help="run the held-out seeds once")
    h.add_argument("--force", action="store_true", help="overwrite a locked run")
    h.add_argument("--budget", type=float, default=None, help="stop starting new runs after this many seconds")
    sub.add_parser("report", help="write held-out results into README.md")
    sub.add_parser("snapshot", help="write ui/public/snapshot.json from held-out results")
    o = sub.add_parser("onboard", help="apply a client's data contract to a fresh export and print the report")
    o.add_argument("client")
    o.add_argument("--seed", type=int, default=1)
    pl = sub.add_parser("plan", help="nightly job: onboard, train and plan the next order for a client")
    pl.add_argument("client")
    pl.add_argument("--seed", type=int, default=1)
    s = sub.add_parser("serve", help="run the API")
    s.add_argument("--port", type=int, default=8870)
    a = p.parse_args(argv)

    if a.cmd == "dev":
        from sda.lab.experiments import run_split

        out = run_split("dev", a.budget)
        if out:
            print(json.dumps({d["design"]: round(d["cost_per_store_week"], 1) for d in out["designs"]}, indent=1))
    elif a.cmd == "heldout":
        if (ROOT / "results" / "heldout.lock.json").exists() and not a.force:
            sys.exit("held-out run is locked; it runs once (use --force only to rebuild a lost file)")
        from sda.lab.experiments import run_split

        if run_split("heldout", a.budget):
            print("results/heldout.json written; run `python scripts/lock.py` once to seal it", file=sys.stderr)
    elif a.cmd == "report":
        from sda.lab.report import write_readme

        write_readme(json.loads((ROOT / "results" / "heldout.json").read_text()))
    elif a.cmd == "snapshot":
        from sda.lab.snapshot import write_snapshot

        write_snapshot()
    elif a.cmd == "onboard":
        from sda.feed.contract import Obs, ingest
        from sda.feed.export import export
        from sda.policy.inventory import Ledger, initial_shelf, run
        from sda.policy.policies import status_quo
        from sda.world.sim import build

        if a.client not in settings().clients:
            sys.exit(f"unknown client {a.client}; known: {', '.join(settings().clients)}")
        w = build(a.client, a.seed)
        led = Ledger.empty(w.n, w.days)
        q = settings().engine["status_quo"]
        run(w, initial_shelf(w), led, 0, w.history_days, status_quo(w, int(q["lookback_days"]), float(q["uplift"])))
        raw = export(w, led, 0, w.history_days)
        rep = ingest(w, raw, Obs.empty(w.n, w.days), 0, w.history_days)
        print(json.dumps(rep.as_dict(), indent=1))
    elif a.cmd == "plan":
        from sda.pipeline import plan

        if a.client not in settings().clients:
            sys.exit(f"unknown client {a.client}; known: {', '.join(settings().clients)}")
        print(json.dumps(plan(a.client, a.seed), indent=1))
    elif a.cmd == "serve":
        import uvicorn

        from sda.api.app import create_app

        uvicorn.run(create_app(), host="0.0.0.0", port=a.port)


if __name__ == "__main__":
    main()
