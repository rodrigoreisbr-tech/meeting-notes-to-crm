"""Step 2 and 3: the model links the note and extracts updates; code validates, resolves dates and routes.

Nothing is written to the CRM by the model. It returns a proposal; `validate` checks it against the CRM,
`route` decides between auto-apply and human review, and `changeset` turns it into explicit operations.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta

from .candidates import find_candidates, is_internal, unknown_domains
from .common import LLM
from .crm import CRM, OPEN_STAGES, PRODUCTS, STAGES
from .dates import resolve

PROMPT_VERSION = "v2"

SYSTEM = f"""You log sales meeting notes into a CRM for Fieldstone Energy (the vendor; fieldstone.energy addresses
are our own salespeople).

Decide:
1. meeting_type: "customer" or "internal" (only Fieldstone people, nothing to log for a customer).
2. account_id: one of the candidate accounts, or null. Candidates come from a search and may be wrong:
   pick one only if the note supports it. Look-alike names exist; use the context (industry, site, people).
   If the customer is clearly a company that is not among the candidates, set account_id null and give
   new_account_name.
3. opportunity_id: one of the chosen account's open opportunities, "NEW" if the note is about a product the
   account has no open opportunity for, or null. Products: {", ".join(PRODUCTS)}.
4. evidence: the shortest verbatim quote from the note that identifies the customer and topic.
5. updates, only if the note states them (otherwise null):
   - next_step: short text; next_step_phrase: the exact words used for when (e.g. "next Tuesday");
     next_step_date: that date as YYYY-MM-DD, computed from the meeting date.
   - stage: only if an outcome of THIS meeting moved an existing deal, one of {", ".join(STAGES)}. Guide: budget
     owner and timeline confirmed -> Qualification; formal proposal requested -> Proposal; proposal accepted in
     principle, contract terms requested -> Negotiation; verbal yes or PO -> Closed Won. Judge the outcome, not the
     next step: "we will send a contract" is a plan, not a stage. Null if nothing changed or the opportunity is new.
   - amount: the new deal size in CAD as an integer, if a figure is stated.
6. contact_changes: list of {{"contact_id", "change"}} only when the note shows a CRM contact changed employer
   or role. A personal e-mail address used for one meeting is not a change.
7. confidence: 0 to 1, your probability that account_id and opportunity_id are both right.

Return JSON with keys: meeting_type, account_id, new_account_name, opportunity_id, new_opportunity_product,
evidence, next_step, next_step_phrase, next_step_date, stage, amount, contact_changes, confidence, reason."""


def user_prompt(note: str, meeting_date: str, candidates: list[dict], unknown: list[str]) -> str:
    return "\n".join([
        f"Meeting date: {meeting_date} ({date.fromisoformat(meeting_date).strftime('%A')})",
        "Candidate accounts (from search, best first):",
        json.dumps(candidates, ensure_ascii=False, indent=1) if candidates else "(none found)",
        f"Corporate e-mail domains in the note that match no account: {unknown or 'none'}",
        "", "Meeting note:", note,
    ])


def _norm(t: str) -> str:
    t = t.lower().replace(chr(0x2019), "'")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9$' ]+", " ", t)).strip()


def quote_found(quote: str | None, note: str) -> bool:
    return bool(quote) and _norm(quote) in _norm(note)


def validate(p: dict, note: str, meeting_date: str, crm: CRM, candidates: list[dict]) -> list[str]:
    """Problems that make the proposal unsafe to apply without a human. Empty list = clean."""
    issues = []
    ids = {c["account_id"] for c in candidates}
    acc = p.get("account_id")
    opp = p.get("opportunity_id")
    if p.get("meeting_type") not in ("customer", "internal"):
        issues.append("meeting_type missing")
    if acc and acc not in ids:
        issues.append(f"account {acc} was not a candidate")
    if opp and opp != "NEW":
        o = crm.opportunities.get(opp)
        if not o:
            issues.append(f"opportunity {opp} does not exist")
        elif o["account_id"] != acc:
            issues.append(f"opportunity {opp} belongs to another account")
        elif o["stage"] not in OPEN_STAGES:
            issues.append(f"opportunity {opp} is closed")
        elif p.get("stage") in STAGES and STAGES.index(p["stage"]) < STAGES.index(o["stage"]):
            issues.append(f"stage would move backwards ({o['stage']} to {p['stage']})")
        elif p.get("stage") in STAGES and STAGES.index(p["stage"]) - STAGES.index(o["stage"]) > 1:
            issues.append(f"stage would skip a step ({o['stage']} to {p['stage']})")
    for ch in p.get("contact_changes") or []:
        c = crm.contacts.get(ch.get("contact_id") if isinstance(ch, dict) else None)
        if not c or c["name"].lower() not in note.lower():
            issues.append("contact change refers to a contact who is not in the note")
    if p.get("stage") and p["stage"] not in STAGES:
        issues.append(f"unknown stage {p['stage']}")
    if p.get("meeting_type") == "customer" and not quote_found(p.get("evidence"), note):
        issues.append("evidence quote not found in note")
    d = p.get("next_step_date")
    if d:
        try:
            dd, md = date.fromisoformat(d), date.fromisoformat(meeting_date)
            if not md <= dd <= md + timedelta(days=120):
                issues.append("next step date outside the expected window")
        except ValueError:
            issues.append("next step date is not a date")
    if p.get("amount") is not None and (not isinstance(p["amount"], int) or p["amount"] <= 0):
        issues.append("amount is not a positive integer")
    return issues


def resolve_date(p: dict, meeting_date: str) -> dict:
    """Code wins over the model on date arithmetic; disagreement is recorded."""
    coded = resolve(p.get("next_step_phrase"), date.fromisoformat(meeting_date))
    p["model_next_step_date"] = p.get("next_step_date")
    if coded:
        p["next_step_date"] = coded.isoformat()
    p["date_source"] = "code" if coded else ("model" if p.get("next_step_date") else None)
    return p


def route(p: dict, issues: list[str], candidates: list[dict], threshold: float) -> tuple[str, list[str]]:
    reasons = list(issues)
    if p.get("meeting_type") == "internal":
        return ("skip" if not issues else "review"), reasons
    conf = float(p.get("confidence") or 0)
    if conf < threshold:
        reasons.append(f"confidence {conf:.2f} below {threshold:.2f}")
    if not p.get("account_id"):
        reasons.append("no existing account: a person must create it")
    if p.get("opportunity_id") == "NEW":
        reasons.append("new opportunity: a person must create it")
    if p.get("contact_changes"):
        reasons.append("contact data change proposed")
    top = next((c for c in candidates if c["account_id"] == p.get("account_id")), None)
    if top and not any(k in s for s in top["signals"] for k in ("domain", "exact e-mail", "full account name")):
        reasons.append("account identified by a partial name or a contact name only")
    return ("auto" if not reasons else "review"), reasons


def changeset(p: dict, crm: CRM, note_id: str) -> list[dict]:
    """Explicit CRM operations. Applied automatically only when routed to auto."""
    ops: list[dict] = []
    opp = p.get("opportunity_id")
    if p.get("meeting_type") != "customer" or not p.get("account_id"):
        return ops
    ops.append({"op": "log_activity", "account_id": p["account_id"], "opportunity_id": opp, "source": note_id})
    if opp and opp != "NEW":
        o = crm.opportunities[opp]
        for f in ("stage", "amount"):
            if p.get(f) is not None and p[f] != o[f]:
                ops.append({"op": "update", "opportunity_id": opp, "field": f, "from": o[f], "to": p[f]})
    if p.get("next_step"):
        ops.append({"op": "create_task", "account_id": p["account_id"], "opportunity_id": opp,
                    "subject": p["next_step"], "due": p.get("next_step_date")})
    return ops


def link(note: str, meeting_date: str, crm: CRM, llm: LLM, model: str, threshold: float = 0.8) -> dict:
    candidates = find_candidates(note, crm)
    unknown = unknown_domains(note, crm)
    call = llm.json(model, SYSTEM, user_prompt(note, meeting_date, candidates, unknown), temperature=0.0, seed=1)
    p = dict(call.data)
    if isinstance(p.get("amount"), float) and p["amount"].is_integer():
        p["amount"] = int(p["amount"])
    p = resolve_date(p, meeting_date)
    current = crm.opportunities.get(p.get("opportunity_id") or "")
    for f in ("stage", "amount"):
        if current and p.get(f) == current[f]:
            p[f] = None  # the model restated the CRM value: no change
    issues = validate(p, note, meeting_date, crm, candidates)
    decision, reasons = route(p, issues, candidates, threshold)
    return {"proposal": p, "candidates": [{"account_id": c["account_id"], "score": c["score"], "signals": c["signals"]}
                                          for c in candidates], "issues": issues,
            "decision": decision, "reasons": reasons, "tokens_in": call.tokens_in, "tokens_out": call.tokens_out,
            "cost_usd": call.cost_usd, "latency_ms": call.latency_ms}


def rules_baseline(note: str, crm: CRM) -> dict:
    """What a keyword-and-domain rule would do, without a model. The bar the agent has to beat."""
    if is_internal(note):
        return {"meeting_type": "internal", "account_id": None, "opportunity_id": None}
    cands = find_candidates(note, crm, top_k=1)
    if not cands or cands[0]["score"] < 0.8:
        return {"meeting_type": "customer", "account_id": None, "opportunity_id": None}
    c = cands[0]
    text = note.lower()
    keys = {"EV Charging": "ev charg", "Solar PPA": "solar", "Energy Monitoring": "monitoring",
            "Demand Response": "demand response", "Energy Audit": "audit"}
    mentioned = [p for p, k in keys.items() if k in text]
    opps = c["open_opportunities"]
    match = [o for o in opps if o["product"] in mentioned]
    if len(match) == 1:
        opp = match[0]["id"]
    elif mentioned and not match:
        opp = "NEW"
    elif len(opps) == 1:
        opp = opps[0]["id"]
    else:
        opp = None
    return {"meeting_type": "customer", "account_id": c["account_id"], "opportunity_id": opp}
