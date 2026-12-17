"""Step 1, deterministic: find which CRM accounts a note could belong to, and why.

A real CRM has thousands of accounts, so the model never sees all of them. This step scores accounts by
signals that are cheap and explainable, and passes only the top few to the model.
"""

from __future__ import annotations

import re

from .crm import CRM

VENDOR_DOMAIN = "fieldstone.energy"
FREE_MAIL = {"gmail.com", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com"}
STOP = {"the", "and", "co", "inc", "group", "of", "services", "centre", "center"}

EMAIL_RE = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)", re.IGNORECASE)


def emails(text: str) -> list[str]:
    return [m.group(0).lower() for m in EMAIL_RE.finditer(text)]


def is_internal(note: str) -> bool:
    """All e-mail addresses belong to the vendor (and there is at least one)."""
    found = emails(note)
    return bool(found) and all(e.endswith("@" + VENDOR_DOMAIN) for e in found)


def _tokens(name: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", name.lower()) if t not in STOP and len(t) > 2]


def find_candidates(note: str, crm: CRM, top_k: int = 5) -> list[dict]:
    text = note.lower()
    found = emails(note)
    domains = {e.split("@", 1)[1] for e in found}
    scores: dict[str, float] = {}
    signals: dict[str, list[str]] = {}

    def add(account_id: str, points: float, why: str) -> None:
        scores[account_id] = scores.get(account_id, 0.0) + points
        signals.setdefault(account_id, []).append(why)

    for a in crm.accounts.values():
        if a["domain"] in domains:
            add(a["id"], 1.0, f"attendee e-mail domain {a['domain']}")
        if a["name"].lower() in text:
            add(a["id"], 0.8, f"full account name '{a['name']}' in note")
        else:
            toks = _tokens(a["name"])
            hits = [t for t in toks if re.search(rf"\b{re.escape(t)}\b", text)]
            if hits:
                add(a["id"], 0.3 * len(hits) / len(toks), f"partial name match: {', '.join(hits)}")
    for c in crm.contacts.values():
        if c["email"].lower() in found:
            add(c["account_id"], 0.9, f"attendee {c['name']} is a contact (exact e-mail)")
        elif c["name"].lower() in text:
            add(c["account_id"], 0.4, f"name of contact {c['name']} in note (e-mail differs or missing)")

    ranked = sorted(scores, key=lambda k: -scores[k])[:top_k]
    out = []
    for aid in ranked:
        a = crm.accounts[aid]
        out.append({
            "account_id": aid, "name": a["name"], "domain": a["domain"], "industry": a["industry"],
            "city": a["city"], "score": round(scores[aid], 2), "signals": signals[aid],
            "open_opportunities": [{k: o[k] for k in ("id", "name", "product", "stage", "amount", "close_date")}
                                   for o in crm.open_opportunities(aid)],
            "contacts": [{k: c[k] for k in ("id", "name", "email", "title")} for c in crm.contacts_of(aid)],
        })
    return out


def unknown_domains(note: str, crm: CRM) -> list[str]:
    """Corporate e-mail domains in the note that match no account: a hint for a new account."""
    known = {a["domain"] for a in crm.accounts.values()}
    found = {e.split("@", 1)[1] for e in emails(note)}
    return sorted(d for d in found if d not in known and d not in FREE_MAIL and d != VENDOR_DOMAIN)
