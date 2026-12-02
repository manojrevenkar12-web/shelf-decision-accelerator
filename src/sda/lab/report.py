"""Writes the held-out results into the README. Numbers are never typed by hand."""

from __future__ import annotations

from typing import Any

from sda.core.settings import ROOT, settings

LABEL = {
    "status_quo": "Buyer's rule today (status quo)",
    "naive_ml": "ML forecast + 20% safety stock (typical proof of concept)",
    "accelerator": "**This accelerator**",
    "no_contract": "Accelerator without the data contract",
    "no_censoring_fix": "Accelerator without unconstraining sold-out days",
    "no_promo_features": "Accelerator without promotion features",
    "no_monitoring": "Accelerator without the store monitor",
}
WHAT_IF = {
    "accelerator": "Service level per category, chosen by replay (as run)",
    "service_formula": "Service level from the cost formula alone",
    "service_95": "Flat 95% service level",
    "service_99": "Flat 99% service level",
    "lead_plus_1": "Supplier lead time one day longer",
}


def gbp(x: float) -> str:
    return f"£{x:,.0f}"


def pct(x: float, signed: bool = False) -> str:
    return f"{x * 100:+.0f}%" if signed else f"{x * 100:.1f}%"


def _at_margin(d: dict[str, Any]) -> float:
    mult = float(settings().engine["costs"]["lost_sale_multiplier"])
    return float(d["lost_per_store_week"] / mult + d["waste_per_store_week"] + d["holding_per_store_week"])


def render(r: dict[str, Any]) -> str:
    d = {x["design"]: x for x in r["designs"]}
    sq, acc, poc = d["status_quo"], d["accelerator"], d["naive_ml"]
    lo, hi = r["saving_per_store_week"]["ci95"]
    out = [
        f"Held-out seeds {', '.join(map(str, r['seeds']))}, run once (config `{r['config_hash']}`): "
        f"{r['retailers']} simulated retailers, {r['series']:,} store-product series each run, twelve live weeks "
        f"({r['store_weeks']:,} store-weeks in total). Every design starts from the same shelves and faces the "
        "same customers.",
        "",
        "| How orders are decided | Cost / store / week | vs status quo | Lost sales | Waste | Holding | Fill rate | Avg stock at cost / store |",
        "|---|--:|--:|--:|--:|--:|--:|--:|",
    ]
    for x in r["designs"]:
        out.append(
            f"| {LABEL[x['design']]} | {gbp(x['cost_per_store_week'])} | {pct(x['vs_status_quo'], True)} "
            f"| {gbp(x['lost_per_store_week'])} | {gbp(x['waste_per_store_week'])} | {gbp(x['holding_per_store_week'])} "
            f"| {pct(x['fill_rate'])} | {gbp(x['stock_value_per_store'])} |"
        )
    out += [
        "",
        "Cost is what the shelf decisions cost: lost sales at 1.5x their margin (the margin plus goodwill and "
        "the rest of the basket), stock thrown away at cost, and stock held at 25% a year. Against the buyer's "
        f"rule the accelerator saves {gbp(r['saving_per_store_week']['mean'])} per store per week "
        f"(95% bootstrap interval {gbp(lo)} to {gbp(hi)} over store-weeks). It holds more stock to do it: "
        f"{gbp(acc['stock_value_per_store'])} per store at cost against {gbp(sq['stock_value_per_store'])}.",
        "",
        f"If a lost sale cost only its margin, the same decisions would cost {gbp(_at_margin(acc))} per store per week "
        f"against {gbp(_at_margin(sq))} for the buyer's rule and {gbp(_at_margin(poc))} for the proof of concept "
        "(the accelerator's service levels were chosen for the 1.5x setting, so this is not its best case).",
        "",
        f"Forecast error (WAPE against true demand): accelerator {pct(acc['wape'])}, proof of concept "
        f"{pct(poc['wape'])}; bias {pct(acc['bias'], True)} and {pct(poc['bias'], True)}.",
        "",
        "**By retailer** (cost per store per week)",
        "",
        "| Retailer | Stores x products | Lead time | Buyer's rule | Proof of concept | Accelerator | Without data contract |",
        "|---|--:|--:|--:|--:|--:|--:|",
    ]
    for c in r["clients"]:
        ds = c["designs"]
        out.append(
            f"| {c['name']} ({c['vertical']}) | {c['stores']} x {c['products']} | {c['lead_time_days']} d "
            f"| {gbp(ds['status_quo']['cost_per_store_week'])} | {gbp(ds['naive_ml']['cost_per_store_week'])} "
            f"| {gbp(ds['accelerator']['cost_per_store_week'])} | {gbp(ds['no_contract']['cost_per_store_week'])} |"
        )
    out += [
        "",
        "**Onboarding: what each retailer's export got wrong** (history file, first held-out seed)",
        "",
        "| Retailer | Rows | Resent rows dropped | Refund rows kept out of demand | Case rows converted | Feed-outage cells marked unknown | Client config lines |",
        "|---|--:|--:|--:|--:|--:|--:|",
    ]
    for c in r["clients"]:
        o = c["onboarding"]
        out.append(
            f"| {c['name']} | {o['rows_in']:,} | {o['duplicate_rows']:,} | {o['refund_rows']:,} | {o['case_rows_converted']:,} "
            f"| {o['outage_cells']:,} | {o['config_lines']} |"
        )
    if r["incidents"]:
        i = r["incidents"][0]
        out += [
            "",
            f"**Live data incident.** On live day {i['first_day']} Northfield's export silently starts reporting bakery "
            "in cases while still labelling it as single items. The contract quarantines the fractional quantities "
            f"({i['quarantined_cells']:,} store-product-days in the first seed) and the accelerator keeps ordering from "
            "its own forecast for those days.",
        ]
    out += [
        "",
        "**What if** (accelerator, cost per store per week)",
        "",
        "| Scenario | " + " | ".join(c["name"] for c in r["clients"]) + " |",
        "|---|" + "--:|" * len(r["clients"]),
    ]
    for k, label in WHAT_IF.items():
        out.append(
            f"| {label} | " + " | ".join(gbp(c["what_if"][k]["cost_per_store_week"]) for c in r["clients"]) + " |"
        )
    out += ["", "Service levels the replay chose, per category:", ""]
    for c in r["clients"]:
        levels = ", ".join(f"{k} {v:.0%}" for k, v in c["service_levels"].items())
        out.append(f"- {c['name']}: {levels}")
    sh = r["shocks"]
    found = [s for s in sh if s["detected_after_days"] is not None]
    if sh:
        delays = sorted(s["detected_after_days"] for s in found)
        out += [
            "",
            f"**Store monitor.** Store-level demand shocks in the live weeks (a competitor opening, a new shopping "
            f"centre): found {len(found)} of {len(sh)}"
            + (f", after {delays[0]} to {delays[-1]} days" if delays else "")
            + f". Alerts on other stores: {sum(s['other_alerts'] for s in sh)} across {len(sh)} retailer-runs with a shock.",
        ]
    acc_g = r["gate_accuracy"]
    out += [
        "",
        f"**Release gate for model changes** (judged on eight held-back weeks of history; right call in "
        f"{acc_g['right']} of {acc_g['total']}, truth measured on the live weeks)",
        "",
        "| Seed | Retailer | Change | Verdict | Why | Live cost before → after |",
        "|--:|---|---|---|---|--:|",
    ]
    for g in r["gates"]:
        out.append(
            f"| {g['seed']} | {g['client']} | {g['id']} {g['title']} | {g['verdict']} | {'; '.join(g['reasons']) or 'no regression found'} "
            f"| {gbp(g['live_cost_before'])} → {gbp(g['live_cost_after'])} |"
        )
    return "\n".join(out)


def write_readme(r: dict[str, Any]) -> None:
    p = ROOT / "README.md"
    text = p.read_text()
    a, b = "<!-- results:start -->", "<!-- results:end -->"
    i, j = text.index(a), text.index(b)
    p.write_text(text[: i + len(a)] + "\n" + render(r) + "\n" + text[j:])
