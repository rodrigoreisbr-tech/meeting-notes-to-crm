"""Offline tests: no API key, no network. The model is replaced by a fake client."""

from __future__ import annotations

import json
from collections import Counter
from datetime import date
from types import SimpleNamespace

from notes2crm.agent import changeset, link, route, rules_baseline, validate
from notes2crm.candidates import find_candidates, is_internal, unknown_domains
from notes2crm.common import DATA, LLM, read_jsonl
from notes2crm.crm import CRM
from notes2crm.dates import resolve
from notes2crm.evaluate import fully_correct, link_ok
from notes2crm.generate import design

CRM_ = CRM.default()
WED = date(2027, 1, 13)  # a Wednesday

NOTE = """Evergreen Plastics - Demand Response
Date: 2027-01-13
Attendees: Jordan Blake <jordan.blake@fieldstone.energy>; Jorge Alvarez <jorge.alvarez@evergreenplastics.com>
- Jorge gave a verbal yes to moving forward with the program.
- Next step: send the draft contract, next Tuesday."""


class FakeClient:
    def __init__(self, payload: dict):
        self.payload = payload
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(self.payload)))],
            usage=SimpleNamespace(prompt_tokens=2000, completion_tokens=150),
        )


def proposal(**kw) -> dict:
    base = {"meeting_type": "customer", "account_id": "A11", "opportunity_id": "O14",
            "evidence": "Jorge gave a verbal yes", "next_step": "send the draft contract",
            "next_step_phrase": "next Tuesday", "next_step_date": "2027-01-19", "stage": "Closed Won",
            "amount": None, "contact_changes": [], "confidence": 0.97}
    base.update(kw)
    return base


# ---------- dates ----------

def test_relative_dates():
    assert resolve("tomorrow", WED) == date(2027, 1, 14)
    assert resolve("next Tuesday", WED) == date(2027, 1, 19)
    assert resolve("next Wednesday", WED) == date(2027, 1, 20)  # never the same day
    assert resolve("in two weeks", WED) == date(2027, 1, 27)
    assert resolve("by the end of the month", WED) == date(2027, 1, 31)
    assert resolve("on February 3", WED) == date(2027, 2, 3)
    assert resolve("on Jan 5", WED) == date(2028, 1, 5)  # already past: next year
    assert resolve("sometime soon", WED) is None and resolve(None, WED) is None


def test_dataset_dates_match_resolver():
    for n in read_jsonl(DATA / "notes.jsonl"):
        t = n["truth"]
        if t["date_phrase"]:
            assert resolve(t["date_phrase"], date.fromisoformat(t["meeting_date"])).isoformat() == t["next_step_date"]


# ---------- candidates ----------

def test_domain_and_contact_email_rank_first():
    c = find_candidates(NOTE, CRM_)
    assert c[0]["account_id"] == "A11"
    assert any("domain" in s for s in c[0]["signals"]) and any("exact e-mail" in s for s in c[0]["signals"])
    assert [o["id"] for o in c[0]["open_opportunities"]] == ["O14"]


def test_lookalike_names_both_become_candidates():
    ids = [c["account_id"] for c in find_candidates("Site visit at Northwind's truck depot.", CRM_)]
    assert {"A01", "A02"} <= set(ids)


def test_contact_name_without_email_is_a_weak_signal():
    c = find_candidates("Attendees: Paul Henderson (Westshore Logistics)", CRM_)
    signals = {x["account_id"]: x["signals"] for x in c}
    assert any("contact Paul Henderson" in s for s in signals["A02"])  # stale CRM employer
    assert any("full account name" in s for s in signals["A20"])  # what the note says


def test_internal_and_unknown_domains():
    assert is_internal("a <jordan.blake@fieldstone.energy>; b <ana.costa@fieldstone.energy>")
    assert not is_internal("a <jordan.blake@fieldstone.energy>; c <x@prdc.net>")
    assert not is_internal("no addresses at all")
    assert unknown_domains("m <m.ellis@quarrylane.ca>, k <k@gmail.com>, j <j@prdc.net>", CRM_) == ["quarrylane.ca"]


# ---------- validation and routing ----------

def cands(note: str = NOTE) -> list[dict]:
    return find_candidates(note, CRM_)


def test_clean_proposal_is_auto_applied():
    p = proposal()
    issues = validate(p, NOTE, "2027-01-13", CRM_, cands())
    assert issues == []
    assert route(p, issues, cands(), 0.8) == ("auto", [])


def test_validation_catches_unsafe_proposals():
    c = cands()
    assert "was not a candidate" in validate(proposal(account_id="A05"), NOTE, "2027-01-13", CRM_, c)[0]
    assert "belongs to another account" in validate(proposal(opportunity_id="O01"), NOTE, "2027-01-13", CRM_, c)[0]
    assert any("backwards" in i for i in validate(proposal(stage="Proposal"), NOTE, "2027-01-13", CRM_, c))
    assert any("not found" in i for i in validate(proposal(evidence="invented"), NOTE, "2027-01-13", CRM_, c))
    assert any("window" in i for i in validate(proposal(next_step_date="2026-01-01"), NOTE, "2027-01-13", CRM_, c))
    bad_contact = proposal(contact_changes=[{"contact_id": "C25", "change": "moved"}])
    assert any("not in the note" in i for i in validate(bad_contact, NOTE, "2027-01-13", CRM_, c))


def test_stage_cannot_skip_a_step():
    note = NOTE.replace("evergreenplastics.com", "summitridgeprop.com").replace("Evergreen Plastics", "Summit Ridge")
    p = proposal(account_id="A12", opportunity_id="O16", stage="Proposal", evidence="Jorge gave a verbal yes")
    assert any("skip a step" in i for i in validate(p, note, "2027-01-13", CRM_, cands(note)))


def test_routing_sends_risky_cases_to_review():
    c = cands()
    assert route(proposal(opportunity_id="NEW"), [], c, 0.8)[0] == "review"
    assert route(proposal(account_id=None, new_account_name="X"), [], c, 0.8)[0] == "review"
    assert route(proposal(confidence=0.5), [], c, 0.8)[0] == "review"
    assert route(proposal(contact_changes=[{"contact_id": "C14", "change": "x"}]), [], c, 0.8)[0] == "review"
    assert route(proposal(meeting_type="internal"), [], c, 0.8)[0] == "skip"
    weak = [{"account_id": "A11", "signals": ["partial name match: evergreen"]}]
    assert route(proposal(), [], weak, 0.8)[0] == "review"


def test_changeset_only_lists_real_changes():
    ops = changeset(proposal(amount=85000), CRM_, "n1")  # 85000 is the current amount
    assert [o["op"] for o in ops] == ["log_activity", "update", "create_task"]
    assert ops[1] == {"op": "update", "opportunity_id": "O14", "field": "stage", "from": "Negotiation",
                      "to": "Closed Won"}
    assert changeset(proposal(meeting_type="internal"), CRM_, "n1") == []


# ---------- end to end with a fake model ----------

def test_link_resolves_date_in_code_and_drops_restated_values():
    wrong_date = proposal(next_step_date="2027-01-18", amount=85000, stage="Closed Won")
    out = link(NOTE, "2027-01-13", CRM_, LLM(FakeClient(wrong_date)), "gpt-4.1")
    p = out["proposal"]
    assert p["next_step_date"] == "2027-01-19" and p["model_next_step_date"] == "2027-01-18"
    assert p["date_source"] == "code"
    assert p["amount"] is None  # equal to the CRM value: not a change
    assert out["decision"] == "auto"
    assert out["cost_usd"] > 0


# ---------- baseline, dataset, scoring ----------

def test_rules_baseline():
    assert rules_baseline(NOTE, CRM_) == {"meeting_type": "customer", "account_id": "A11", "opportunity_id": "O14"}
    assert rules_baseline("a <jordan.blake@fieldstone.energy>", CRM_)["meeting_type"] == "internal"


def test_design_is_deterministic_and_covers_every_case():
    a, b = design(), design()
    assert a == b and len(a) == 60
    assert Counter(s["kind"] for s in a) == {"clear": 16, "two_open_opps": 12, "lookalike": 6, "personal_email": 6,
                                             "moved_contact": 3, "new_opportunity": 6, "unknown_account": 5,
                                             "internal": 6}


def test_scoring_helpers():
    t = {"kind": "clear", "account_id": "A11", "opportunity_id": "O14", "next_step_date": "2027-01-19",
         "stage": "Closed Won", "amount": None}
    assert link_ok(proposal(), t) and fully_correct(proposal(), t)
    assert not fully_correct(proposal(stage=None), t)
