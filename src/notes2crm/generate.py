"""Synthetic meeting notes with a known answer.

Scenarios are designed in code (who attended, which account and opportunity, what changed, when the next
step is). A writer model turns each scenario into a realistic meeting note. The scenario is the label.
"""

from __future__ import annotations

import calendar
import random
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from .common import DATA, LLM, write_jsonl
from .crm import CRM, OPEN_STAGES, PRODUCTS, STAGES

VENDOR = "Fieldstone Energy"
VENDOR_DOMAIN = "fieldstone.energy"
REPS = [("Jordan Blake", "jordan.blake@fieldstone.energy"), ("Ana Costa", "ana.costa@fieldstone.energy")]

TOPICS = {
    "Energy Monitoring": "submetering and a live dashboard of electricity use per site",
    "Solar PPA": "a rooftop or ground solar power purchase agreement with no upfront cost",
    "EV Charging": "installing and operating EV chargers",
    "Demand Response": "getting paid by the utility to cut load during peak events",
    "Energy Audit": "an on-site audit with a list of savings measures",
}

# phrase -> function(meeting_date) -> absolute date
DATE_PHRASES = {
    "tomorrow": lambda d: d + timedelta(days=1),
    "next Tuesday": lambda d: d + timedelta(days=(1 - d.weekday()) % 7 or 7),
    "in two weeks": lambda d: d + timedelta(days=14),
    "by the end of the month": lambda d: d.replace(day=calendar.monthrange(d.year, d.month)[1]),
    "explicit": lambda d: d + timedelta(days=9),
}

NEXT_STEPS = [
    "send the revised proposal", "hold a site walk with the facilities team", "share two customer references",
    "send the draft contract for legal review", "present the savings model to the CFO",
    "send a utility bill data request", "schedule a technical call with their electrician",
]

STAGE_MOVES = {
    "Discovery": ("Qualification", "they confirmed budget owner and a timeline"),
    "Qualification": ("Proposal", "they asked for a formal proposal"),
    "Proposal": ("Negotiation", "they accepted the proposal in principle and asked for contract terms"),
    "Negotiation": ("Closed Won", "they gave a verbal yes and the PO is being issued"),
}

UNKNOWN_COMPANIES = [("Redcedar Dental Group", "redcedardental.ca"), ("Alder Bay Fisheries", "alderbayfish.com"),
                     ("Quarry Lane Apartments", "quarrylane.ca"), ("Brightwater Laundry Services", "bwlaundry.com"),
                     ("Spruce Hollow Golf Club", "sprucehollowgolf.ca")]

INTERNAL_TOPICS = ["weekly pipeline review", "Q1 territory planning", "pricing update for Energy Monitoring",
                   "onboarding a new sales hire", "CRM hygiene and forecast clean-up", "marketing webinar planning"]


def _meeting_date(rng: random.Random) -> date:
    while True:
        d = date(2027, 1, 4) + timedelta(days=rng.randrange(0, 40))
        if d.weekday() in (2, 3, 4) and d.day <= 24:  # Wed to Fri, not in the last days of the month
            return d


def _followup(rng: random.Random, d: date) -> dict:
    phrase = rng.choice(list(DATE_PHRASES))
    target = DATE_PHRASES[phrase](d)
    said = f"on {target.strftime('%B')} {target.day}" if phrase == "explicit" else phrase
    return {"next_step": rng.choice(NEXT_STEPS), "date_phrase": said, "next_step_date": target.isoformat()}


def design(seed: int = 11) -> list[dict]:
    rng = random.Random(seed)
    crm = CRM.default()
    acc = crm.accounts
    single = [a for a in acc if len(crm.open_opportunities(a)) == 1]
    double = [a for a in acc if len(crm.open_opportunities(a)) == 2]
    out: list[dict] = []

    def customer(kind: str, account_id: str, opp: dict | None, attendees: list[str], hints: str = "",
                 product: str | None = None) -> None:
        d = _meeting_date(rng)
        s = {"kind": kind, "meeting_date": d.isoformat(), "attendees": [f"{n} <{e}>" for n, e in REPS[:1]] + attendees,
             "account_id": account_id, "opportunity_id": opp["id"] if opp else "NEW",
             "product": opp["product"] if opp else product, "hints": hints, **_followup(rng, d),
             "stage": None, "stage_reason": None, "amount": None}
        if opp and rng.random() < 0.45:
            s["stage"], s["stage_reason"] = STAGE_MOVES[opp["stage"]]
        if rng.random() < 0.3:
            base = opp["amount"] if opp else 50000
            s["amount"] = int(round(base * rng.choice([0.8, 0.9, 1.15, 1.25]), -3))
        out.append(s)

    def people(account_id: str) -> list[str]:
        cs = crm.contacts_of(account_id)
        return [f"{c['name']} <{c['email']}>" for c in rng.sample(cs, min(len(cs), rng.choice([1, 2])))]

    for _ in range(16):  # clear: one open opportunity, corporate email
        a = rng.choice(single)
        customer("clear", a, crm.open_opportunities(a)[0], people(a))
    for _ in range(12):  # two open opportunities: the topic decides which one
        a = rng.choice(double)
        customer("two_open_opps", a, rng.choice(crm.open_opportunities(a)), people(a))
    lookalikes = [
        ("A02", "O03", ("Refer to the customer only as 'Northwind'. Make clear from context that it is their truck "
                       "depot and fleet.")),
        ("A04", "O06", ("Refer to the customer only as 'Harbor Point'. Make clear from context that it is the marina "
                       "(docks, boat slips), not a hotel.")),
        ("A01", "O02", ("Refer to the customer only as 'Northwind'. Make clear from context that it is the food "
                       "distribution centre in Calgary.")),
        ("A03", "O05", ("Refer to the customer only as 'Harbor Point'. Make clear from context that it is the "
                       "hotel (guest parking, rooms).")),
        ("A10", None, ("Refer to the customer only as 'Copperleaf'. Make clear from context that it is the "
                      "charitable foundation (donors, the donated community hall), not the school district.")),
        ("A09", "O13", ("Refer to the customer only as 'Copperleaf'. Make clear from context that it is the school "
                       "district's bus fleet.")),
    ]
    for a, o, hint in lookalikes:  # look-alike names, attendees on personal email
        first = rng.choice(["sam", "jo", "alex", "kim", "lee", "pat"])
        customer("lookalike", a, crm.opportunities[o] if o else None,
                 [f"{first.title()} R. <{first}.r{rng.randint(10, 99)}@gmail.com>"], hint,
                 product=None if o else "Energy Audit")
    personal = ["C12", "C04", "C15", "C21", "C09", "C18"]
    for cid in personal:  # known contact name, personal email address
        c = crm.contacts[cid]
        a = c["account_id"]
        handle = c["name"].lower().replace(" ", ".")
        customer("personal_email", a, rng.choice(crm.open_opportunities(a)),
                 [f"{c['name']} <{handle}{rng.randint(1, 99)}@gmail.com>"],
                 "Do not write the company name anywhere; mention only the product topic and site details.")
    for _ in range(3):  # contact changed employer: CRM is out of date
        customer("moved_contact", "A20", crm.opportunities["O24"],
                 ["Paul Henderson <paul.henderson@westshorelog.com>"],
                 "Mention that Paul recently joined Westshore Logistics from another company.")
    for a, product in [("A05", "EV Charging"), ("A11", "Solar PPA"), ("A13", "Energy Audit"),
                       ("A16", "Solar PPA"), ("A19", "Energy Monitoring"), ("A14", "Demand Response")]:
        customer("new_opportunity", a, None, people(a), "This is a new need, different from anything discussed before.",
                 product=product)
    for name, domain in UNKNOWN_COMPANIES:  # prospect that is not in the CRM yet
        d = _meeting_date(rng)
        out.append({"kind": "unknown_account", "meeting_date": d.isoformat(),
                    "attendees": [f"{REPS[1][0]} <{REPS[1][1]}>", f"Morgan Ellis <m.ellis@{domain}>"],
                    "account_id": None, "opportunity_id": "NEW", "new_account_name": name,
                    "product": rng.choice(PRODUCTS), "hints": f"The company is {name}.", **_followup(rng, d),
                    "stage": None, "stage_reason": None, "amount": None})
    for topic in INTERNAL_TOPICS:  # internal meetings: nothing to log
        d = _meeting_date(rng)
        out.append({"kind": "internal", "meeting_date": d.isoformat(),
                    "attendees": [f"{n} <{e}>" for n, e in REPS], "account_id": None, "opportunity_id": None,
                    "product": None, "hints": f"Internal meeting: {topic}. It may mention customers in passing.",
                    "next_step": None, "date_phrase": None, "next_step_date": None, "stage": None,
                    "stage_reason": None, "amount": None})
    rng.shuffle(out)
    for i, s in enumerate(out, 1):
        s["id"] = f"note-{i:03d}"
    assert all(s["stage"] in (None, *STAGES) for s in out)
    assert all(o["stage"] in OPEN_STAGES for s in out if s.get("opportunity_id") not in (None, "NEW")
               for o in [crm.opportunities[s["opportunity_id"]]])
    return out


WRITER_SYSTEM = f"""You write realistic meeting notes taken by a salesperson at {VENDOR}, a company that sells
energy services (energy monitoring, solar PPAs, EV charging, demand response, energy audits) to businesses.
Write in English, 8 to 18 lines: a title line, a date line, an attendees line, then short bullet points.
Follow the scenario exactly. Do not invent other companies' names. Do not mention CRM ids.
If a date phrase is given, use those exact words for the next step and do not convert it to a calendar date.
Return JSON: {{"note": "..."}}"""


def writer_prompt(s: dict, crm: CRM) -> str:
    lines = [f"Meeting date: {s['meeting_date']} ({date.fromisoformat(s['meeting_date']).strftime('%A')})",
             "Attendees: " + "; ".join(s["attendees"])]
    if s["kind"] == "internal":
        lines.append(s["hints"])
        return "\n".join(lines)
    if s.get("account_id") and s["kind"] not in ("lookalike", "personal_email"):
        lines.append(f"Customer: {crm.accounts[s['account_id']]['name']}")
    lines.append(f"Topic: {s['product']}: {TOPICS[s['product']]}")
    if s.get("hints"):
        lines.append(s["hints"])
    lines.append(f"Next step agreed: {s['next_step']}, {s['date_phrase']}.")
    if s["stage_reason"]:
        lines.append(f"Progress in this meeting: {s['stage_reason']}.")
    if s["amount"]:
        lines.append(f"Money: the deal size discussed is now about ${s['amount']:,} CAD.")
    return "\n".join(lines)


def generate(model: str = "gpt-4.1", workers: int = 8, llm: LLM | None = None) -> dict:
    llm = llm or LLM()
    crm = CRM.default()
    crm.save(DATA / "crm.json")
    scenarios = design()

    def write(s: dict) -> dict:
        call = llm.json(model, WRITER_SYSTEM, writer_prompt(s, crm), temperature=0.7, seed=int(s["id"][-3:]))
        return {"id": s["id"], "note": call.data.get("note", ""), "truth": s, "writer_cost_usd": round(call.cost_usd, 5)}

    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(write, scenarios))
    write_jsonl(DATA / "notes.jsonl", rows)
    return {"notes": len(rows), "cost_usd": round(sum(r["writer_cost_usd"] for r in rows), 4),
            "empty": sum(not r["note"] for r in rows)}
