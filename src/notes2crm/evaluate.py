"""Run the agent on every note and score it against the scenario labels."""

from __future__ import annotations

import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from .agent import link, route, rules_baseline
from .common import DATA, LLM, RESULTS, read_jsonl, write_jsonl
from .crm import CRM

MODELS = ["gpt-4.1-mini", "gpt-4.1"]
THRESHOLDS = [0.5, 0.6, 0.7, 0.8, 0.9, 0.95]


def link_ok(pred: dict, truth: dict) -> bool:
    return pred.get("account_id") == truth["account_id"] and pred.get("opportunity_id") == truth["opportunity_id"]


def fields_ok(pred: dict, truth: dict) -> dict:
    """Per-field correctness for customer notes. None in the label means 'no change stated'."""
    customer = truth["kind"] != "internal"
    return {
        "next_step_date": (pred.get("next_step_date") == truth["next_step_date"]) if customer else None,
        "model_date": (pred.get("model_next_step_date") == truth["next_step_date"]) if customer else None,
        # a new opportunity's first stage is a setup choice, not an update to score
        "stage": (pred.get("stage") == truth["stage"]) if customer and truth["opportunity_id"] != "NEW" else None,
        "amount": (pred.get("amount") == truth["amount"]) if customer else None,
    }


def fully_correct(pred: dict, truth: dict) -> bool:
    if not link_ok(pred, truth):
        return False
    return all(v in (True, None) for k, v in fields_ok(pred, truth).items() if k != "model_date")


def run_model(model: str, notes: list[dict], crm: CRM, llm: LLM, workers: int = 8) -> list[dict]:
    def one(n: dict) -> dict:
        out = link(n["note"], n["truth"]["meeting_date"], crm, llm, model)
        return {"id": n["id"], "model": model, **out}

    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(one, notes))
    write_jsonl(RESULTS / "runs" / f"{model.replace('.', '_')}.jsonl", rows)
    return rows


def analyze(model: str, rows: list[dict], notes: list[dict]) -> dict:
    truth = {n["id"]: n["truth"] for n in notes}
    by_kind: dict[str, list[bool]] = defaultdict(list)
    f_counts: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        t, p = truth[r["id"]], r["proposal"]
        by_kind[t["kind"]].append(link_ok(p, t))
        for k, v in fields_ok(p, t).items():
            if v is not None:
                f_counts[k].append(v)
    links = [x for v in by_kind.values() for x in v]

    # Routing: as run (threshold 0.8), plus a sweep that re-routes with the stored confidence.
    sweep = []
    for th in THRESHOLDS:
        auto = []
        for r in rows:
            decision, _ = route(r["proposal"], r["issues"], r["candidates"], th)
            if decision == "auto":
                auto.append(fully_correct(r["proposal"], truth[r["id"]]))
        sweep.append({"threshold": th, "auto_rate": round(len(auto) / len(rows), 3),
                      "auto_precision": round(sum(auto) / len(auto), 3) if auto else None})

    decided = [r for r in rows if r["decision"] == "auto"]
    conf_wrong = [float(r["proposal"].get("confidence") or 0) for r in rows
                  if not fully_correct(r["proposal"], truth[r["id"]])]
    moved = [r for r in rows if truth[r["id"]]["kind"] == "moved_contact"]
    moved_total = len(moved)
    moved_hit = sum(any(isinstance(c, dict) and c.get("contact_id") == "C22"
                        for c in r["proposal"].get("contact_changes") or []) for r in moved)
    other_changes = sum(bool(r["proposal"].get("contact_changes")) for r in rows
                        if truth[r["id"]]["kind"] != "moved_contact")
    wrong = [r for r in rows if not fully_correct(r["proposal"], truth[r["id"]]) and truth[r["id"]]["kind"] != "internal"]
    return {
        "model": model,
        "link_accuracy": round(sum(links) / len(links), 3),
        "link_by_kind": {k: f"{sum(v)}/{len(v)}" for k, v in sorted(by_kind.items())},
        "field_accuracy": {k: round(sum(v) / len(v), 3) for k, v in f_counts.items()},
        "fully_correct": round(sum(fully_correct(r["proposal"], truth[r["id"]]) for r in rows) / len(rows), 3),
        "auto_rate": round(len(decided) / len(rows), 3),
        "auto_precision": round(sum(fully_correct(r["proposal"], truth[r["id"]]) for r in decided) / len(decided), 3)
        if decided else None,
        "errors_caught_by_review": f"{sum(r['decision'] != 'auto' for r in wrong)}/{len(wrong)}",
        "skipped_internal": sum(r["decision"] == "skip" for r in rows),
        "validation_flags": sum(bool(r["issues"]) for r in rows),
        "threshold_sweep": sweep,
        "confidence_min": min(float(r["proposal"].get("confidence") or 0) for r in rows),
        "confidence_mean_when_wrong": round(sum(conf_wrong) / len(conf_wrong), 3) if conf_wrong else None,
        "moved_contact_detected": f"{moved_hit}/{moved_total}",
        "contact_changes_proposed_elsewhere": other_changes,
        "cost_per_note_usd": round(sum(r["cost_usd"] for r in rows) / len(rows), 6),
        "latency_p50_s": round(sorted(r["latency_ms"] for r in rows)[len(rows) // 2] / 1000, 2),
    }


def baseline(notes: list[dict], crm: CRM) -> dict:
    by_kind: dict[str, list[bool]] = defaultdict(list)
    for n in notes:
        by_kind[n["truth"]["kind"]].append(link_ok(rules_baseline(n["note"], crm), n["truth"]))
    links = [x for v in by_kind.values() for x in v]
    return {"model": "rules only (domain + name + keyword)", "link_accuracy": round(sum(links) / len(links), 3),
            "link_by_kind": {k: f"{sum(v)}/{len(v)}" for k, v in sorted(by_kind.items())}}


def report(rows_by_model: dict[str, list[dict]], notes: list[dict], crm: CRM, run_date: str) -> dict:
    out = {"date": run_date, "notes": len(notes), "baseline": baseline(notes, crm),
           "models": [analyze(m, rows, notes) for m, rows in rows_by_model.items()]}
    (RESULTS / "latest.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    (RESULTS / "latest.md").write_text(to_markdown(out), encoding="utf-8")
    return out


def run_all(llm: LLM | None = None) -> dict:
    llm = llm or LLM()
    crm = CRM.load(DATA / "crm.json")
    notes = read_jsonl(DATA / "notes.jsonl")
    rows = {m: run_model(m, notes, crm, llm) for m in MODELS}
    return report(rows, notes, crm, date.today().isoformat())


def rebuild() -> dict:
    crm = CRM.load(DATA / "crm.json")
    notes = read_jsonl(DATA / "notes.jsonl")
    previous = RESULTS / "latest.json"
    run_date = json.loads(previous.read_text())["date"] if previous.exists() else date.today().isoformat()
    rows = {m: read_jsonl(RESULTS / "runs" / f"{m.replace('.', '_')}.jsonl") for m in MODELS}
    return report(rows, notes, crm, run_date)


def to_markdown(r: dict) -> str:
    kinds = list(r["baseline"]["link_by_kind"])
    lines = [f"# Results ({r['date']}, {r['notes']} notes)", "",
             "## Linking (account and opportunity both right)", "",
             "| Case | " + " | ".join([r["baseline"]["model"]] + [m["model"] for m in r["models"]]) + " |",
             "|---|" + "---|" * (1 + len(r["models"]))]
    for k in kinds:
        lines.append(f"| {k} | " + " | ".join([r["baseline"]["link_by_kind"][k]] +
                                              [m["link_by_kind"].get(k, "-") for m in r["models"]]) + " |")
    lines.append("| **all** | " + " | ".join([f"**{r['baseline']['link_accuracy']:.0%}**"] +
                                            [f"**{m['link_accuracy']:.0%}**" for m in r["models"]]) + " |")
    lines += ["", "## Fields, routing, cost", "", "| Metric | " + " | ".join(m["model"] for m in r["models"]) + " |",
              "|---|" + "---|" * len(r["models"])]
    rowsdef = [
        ("Next-step date (code resolves the phrase)", lambda m: f"{m['field_accuracy']['next_step_date']:.0%}"),
        ("Next-step date (model's own arithmetic)", lambda m: f"{m['field_accuracy']['model_date']:.0%}"),
        ("Stage", lambda m: f"{m['field_accuracy']['stage']:.0%}"),
        ("Amount", lambda m: f"{m['field_accuracy']['amount']:.0%}"),
        ("Note fully correct (link + all fields)", lambda m: f"{m['fully_correct']:.0%}"),
        ("Auto-applied (threshold 0.8)", lambda m: f"{m['auto_rate']:.0%}"),
        ("Precision of auto-applied", lambda m: f"{m['auto_precision']:.0%}" if m["auto_precision"] is not None else "-"),
        ("Wrong notes sent to review", lambda m: m["errors_caught_by_review"]),
        ("Lowest self-reported confidence (any note)", lambda m: f"{m['confidence_min']:.2f}"),
        ("Mean confidence on wrong notes", lambda m: f"{m['confidence_mean_when_wrong']:.2f}"
         if m["confidence_mean_when_wrong"] is not None else "-"),
        ("Contact who changed employer detected", lambda m: m["moved_contact_detected"]),
        ("Contact changes proposed elsewhere (false alarms)", lambda m: str(m["contact_changes_proposed_elsewhere"])),
        ("Cost per note", lambda m: f"${m['cost_per_note_usd']:.5f}"),
        ("Latency p50", lambda m: f"{m['latency_p50_s']}s"),
    ]
    for label, fn in rowsdef:
        lines.append(f"| {label} | " + " | ".join(fn(m) for m in r["models"]) + " |")
    lines += ["", "## Threshold sweep (auto rate / precision of auto)", "",
              "| Threshold | " + " | ".join(m["model"] for m in r["models"]) + " |", "|---|" + "---|" * len(r["models"])]
    for i, th in enumerate(t["threshold"] for t in r["models"][0]["threshold_sweep"]):
        cells = []
        for m in r["models"]:
            s = m["threshold_sweep"][i]
            cells.append(f"{s['auto_rate']:.0%} / " + (f"{s['auto_precision']:.0%}" if s["auto_precision"] is not None
                                                      else "-"))
        lines.append(f"| {th} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"
