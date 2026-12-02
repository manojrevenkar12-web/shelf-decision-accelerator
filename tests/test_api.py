from __future__ import annotations

from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

from sda.api.app import catalogue, create_app
from sda.feed.export import export
from sda.policy.inventory import Ledger, initial_shelf, run
from sda.policy.policies import status_quo


def _client(tmp_path: Path) -> TestClient:
    d = tmp_path / "northfield-grocer"
    d.mkdir()
    pd.DataFrame(
        {
            "store": ["NO001", "NO001", "NO002"],
            "product": ["NO-10001", "NO-10002", "NO-10001"],
            "order_units": [12, 0, 6],
        }
    ).to_parquet(d / "plan.parquet")
    (d / "meta.json").write_text('{"order_lines": 2}')
    return TestClient(create_app(tmp_path))


def test_health_clients_and_orders(tmp_path: Path) -> None:
    c = _client(tmp_path)
    assert c.get("/healthz").json()["ok"]
    names = {x["client"]: x for x in c.get("/v1/clients").json()}
    assert names["northfield-grocer"]["plan_ready"] and not names["harbour-home"]["plan_ready"]
    r = c.get("/v1/clients/northfield-grocer/orders", params={"min_units": 1}).json()
    assert r["rows"] == 2
    r = c.get("/v1/clients/northfield-grocer/orders", params={"store": "NO002"}).json()
    assert r["rows"] == 1
    assert c.get("/v1/clients/harbour-home/orders").status_code == 404
    assert c.get("/v1/clients/nope/orders").status_code == 404
    m = c.get("/metrics").text
    assert 'sda_plan_order_lines{client="northfield-grocer"} 2' in m
    assert "sda_requests_total" in m


def test_contract_check_reports_what_was_wrong(tmp_path: Path) -> None:
    c = _client(tmp_path)
    w = catalogue("northfield-grocer")
    led = Ledger.empty(w.n, w.days)
    run(w, initial_shelf(w), led, 0, 40, status_quo(w, 28, 1.25))
    csv = export(w, led, 0, 40).to_csv(index=False)
    r = c.post("/v1/clients/northfield-grocer/contract/check", content=csv, headers={"content-type": "text/csv"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["rows_in"] > 0 and body["duplicate_rows"] >= 0 and body["days"] == 40
    bad = c.post("/v1/clients/northfield-grocer/contract/check", content="a,b\n1,2\n")
    assert bad.status_code == 422
    assert 'sda_contract_rows_total{client="northfield-grocer"}' in c.get("/metrics").text
