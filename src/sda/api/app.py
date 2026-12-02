"""HTTP API: check a retailer's export against its contract, and serve the nightly order plan.

The API never trains or decides; the nightly job (`sda plan`) writes the plan it serves.
"""

from __future__ import annotations

import io
import json
import time
from collections import Counter
from functools import cache
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request, Response

from sda.core.settings import ROOT, settings
from sda.feed.contract import ContractError, Obs, ingest
from sda.pipeline import artifacts_dir
from sda.world.sim import World, build


@cache
def catalogue(client: str) -> World:
    """Store and product master for a client (ids, packs, launches, trading calendar)."""
    return build(client, 1)


def create_app(artifacts: Path | None = None) -> FastAPI:
    app = FastAPI(title="Shelf decision accelerator", version="0.1.0")
    root = artifacts or artifacts_dir()
    requests: Counter[tuple[str, int]] = Counter()
    rows_checked: Counter[str] = Counter()
    quarantined: Counter[str] = Counter()

    @app.middleware("http")
    async def count(request: Request, call_next: Any) -> Response:
        t = time.time()
        resp: Response = await call_next(request)
        route = request.scope.get("route")
        path = getattr(route, "path", request.url.path)
        requests[(path, resp.status_code)] += 1
        resp.headers["x-elapsed-ms"] = f"{(time.time() - t) * 1000:.1f}"
        return resp

    def known(client: str) -> dict[str, Any]:
        c = settings().clients.get(client)
        if c is None:
            raise HTTPException(404, f"unknown client {client}")
        return c

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        return {"ok": True, "clients": sorted(settings().clients)}

    @app.get("/metrics")
    def metrics() -> Response:
        lines = ["# TYPE sda_requests_total counter"]
        lines += [f'sda_requests_total{{path="{p}",status="{s}"}} {n}' for (p, s), n in sorted(requests.items())]
        lines.append("# TYPE sda_contract_rows_total counter")
        lines += [f'sda_contract_rows_total{{client="{c}"}} {n}' for c, n in sorted(rows_checked.items())]
        lines.append("# TYPE sda_contract_quarantined_total counter")
        lines += [f'sda_contract_quarantined_total{{client="{c}"}} {n}' for c, n in sorted(quarantined.items())]
        lines.append("# TYPE sda_plan_order_lines gauge")
        for c in sorted(settings().clients):
            meta = root / c / "meta.json"
            if meta.exists():
                lines.append(f'sda_plan_order_lines{{client="{c}"}} {json.loads(meta.read_text())["order_lines"]}')
        return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")

    @app.get("/v1/clients")
    def clients() -> list[dict[str, Any]]:
        out = []
        for name, c in sorted(settings().clients.items()):
            out.append(
                {
                    "client": name,
                    "name": c["name"],
                    "vertical": c["vertical"],
                    "stores": c["stores"],
                    "products": c["products"],
                    "lead_time_days": c["lead_time_days"],
                    "order_days": c["order_days"],
                    "plan_ready": (root / name / "plan.parquet").exists(),
                }
            )
        return out

    @app.post("/v1/clients/{client}/contract/check")
    async def check(client: str, request: Request) -> dict[str, Any]:
        """Apply the client's contract to a CSV export and report what was wrong with it."""
        known(client)
        body = await request.body()
        try:
            raw = pd.read_csv(io.BytesIO(body), dtype=str)
        except Exception as exc:  # pandas raises several types for unreadable CSV
            raise HTTPException(400, f"not a CSV file: {exc}") from exc
        w = catalogue(client)
        spec = w.cfg["contract"]
        date_col = spec["columns"]["date"]
        if date_col not in raw.columns:
            raise HTTPException(422, f"missing columns: {date_col}")
        dates = pd.to_datetime(raw[date_col], format=spec["date_format"], errors="coerce")
        if dates.notna().sum() == 0:
            raise HTTPException(422, "no parseable dates")
        start = max(0, int((dates.min() - w.dates[0]).days))
        stop = min(w.days, int((dates.max() - w.dates[0]).days) + 1)
        try:
            rep = ingest(w, raw, Obs.empty(w.n, w.days), start, stop)
        except ContractError as exc:
            raise HTTPException(422, str(exc)) from exc
        rows_checked[client] += rep.rows_in
        quarantined[client] += rep.quarantined_cells
        return {"client": client, "days": stop - start, **rep.as_dict()}

    @app.get("/v1/clients/{client}/orders")
    def orders(client: str, store: str | None = Query(None), min_units: int = Query(0, ge=0)) -> dict[str, Any]:
        known(client)
        path = root / client / "plan.parquet"
        if not path.exists():
            raise HTTPException(404, f"no plan yet for {client}; run `sda plan {client}`")
        con = duckdb.connect()
        sql = "SELECT * FROM read_parquet(?) WHERE order_units >= ?"
        args: list[Any] = [str(path), min_units]
        if store:
            sql += " AND store = ?"
            args.append(store)
        df = con.execute(sql + " ORDER BY store, product", args).df()
        con.close()
        return {"client": client, "rows": len(df), "orders": json.loads(df.to_json(orient="records"))}

    @app.get("/v1/report")
    def report() -> dict[str, Any]:
        p = ROOT / "results" / "heldout.json"
        if not p.exists():
            raise HTTPException(404, "no held-out results yet")
        r = json.loads(p.read_text())
        return {k: r[k] for k in ("seeds", "config_hash", "designs", "saving_per_store_week", "gate_accuracy")}

    return app
