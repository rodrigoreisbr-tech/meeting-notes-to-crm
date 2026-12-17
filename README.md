# meeting-notes-to-crm

**An agent that files sales meeting notes into the CRM, and knows when to ask a person instead.**

Salespeople take notes in a notes app and the CRM stays out of date. This agent reads a note, finds the right account and opportunity (even with look-alike company names, personal e-mail addresses or a contact who changed jobs), extracts the next step, stage and deal size, and returns an explicit changeset. Code validates every proposal against the CRM and decides whether it is safe to apply or must go to a human review queue.

[![ci](https://github.com/rodrigoreisbr-tech/meeting-notes-to-crm/actions/workflows/ci.yml/badge.svg)](https://github.com/rodrigoreisbr-tech/meeting-notes-to-crm/actions/workflows/ci.yml)

## Results (60 notes, fictional CRM)

| | Rules only | gpt-4.1-mini | gpt-4.1 |
|---|---|---|---|
| Account and opportunity both right | 72% | 98% | **100%** |
| Look-alike company names (6) | 0/6 | 6/6 | 6/6 |
| Customer on a personal e-mail (6) | 0/6 | 5/6 | 6/6 |
| Company not in the CRM yet (5) | 0/5 | 5/5 | 5/5 |
| Note fully correct (link + date + stage + amount) | n/a | 93% | 92% |
| Applied without review | n/a | 43% | 42% |
| **Precision of what was applied without review** | n/a | 92% | **100%** |
| Wrong notes caught by the review queue | n/a | 2 of 4 | **5 of 5** |
| Contact who changed employer detected | n/a | 3/3 | 3/3 |
| Cost per note | free | $0.0007 | $0.0038 |

Full tables in [`results/latest.md`](results/latest.md). Rules only = e-mail domain, name and product keyword matching, the bar the model has to clear.

What the numbers say:

1. **Rules are enough for the easy 70%.** Domain match plus a product keyword links every clean note. The model earns its cost on the rest: look-alike names, personal e-mails, new prospects.
2. **The model's confidence is useless for routing.** It reported 0.95 to 1.0 on every note, including the wrong ones (mean 0.99). Changing the threshold from 0.5 to 0.95 changed nothing. Routing runs on evidence that code can check instead.
3. **Guardrails in code catch what the model gets wrong.** With gpt-4.1, all 5 notes with a wrong field were stopped by the rule "a meeting moves a deal at most one stage". Nothing wrong was applied.
4. **Let the model read and let code calculate.** The model copies the date phrase ("next Tuesday") and code turns it into a date. The model's own arithmetic was right 98 to 100% of the time; the code is right every time.

## How it works

```
note ──► 1. candidates (code)      email domain, exact contact e-mail, account name, contact name ──► top 5 accounts
     ──► 2. proposal (model)       account, opportunity or NEW, evidence quote, next step phrase, stage, amount
     ──► 3. checks (code)          ids exist and belong together, stage moves forward one step at most,
                                   evidence quote is in the note, date in a sane window, contact named in the note
     ──► 4. route (code)           auto-apply / human review (with reasons) / skip internal meeting
     ──► 5. changeset              log_activity, update stage or amount (from -> to), create_task with due date
```

The model never writes to the CRM. It cannot invent an account or opportunity id: only candidates are accepted, and the opportunity must belong to the chosen account and be open. Creating a new account or opportunity, or changing a contact's employer, always goes to a person.

A note is applied automatically only if the checks pass and the account is backed by an e-mail domain, a known contact's exact address, or its full name in the note. A partial name ("Northwind") goes to review even when the model is right, because two accounts share it.

Example: a clean note goes straight through. The output of `notes2crm link examples/note-036.txt --date 2027-01-13`, trimmed:

```json
"decision": "auto",
"proposal": {"account_id": "A11", "opportunity_id": "O14", "stage": "Closed Won",
             "evidence": "Jorge gave a verbal yes to moving forward with the program.",
             "next_step_phrase": "next Tuesday", "next_step_date": "2027-01-19", "date_source": "code"},
"changeset": [
  {"op": "log_activity", "account_id": "A11", "opportunity_id": "O14"},
  {"op": "update", "opportunity_id": "O14", "field": "stage", "from": "Negotiation", "to": "Closed Won"},
  {"op": "create_task", "subject": "Jordan to send draft contract to Jorge for review", "due": "2027-01-19"}]
```

A note that says only "Northwind's truck depot" gets the right answer (Northwind Freight, not Northwind Foods), but lands in review with the reason `account identified by a partial name or a contact name only`.

## The dataset

Real notes contain customer data, so everything here is invented: a CRM of 20 accounts, 25 contacts and 24 opportunities for a fictional energy-services vendor ([`crm.py`](src/notes2crm/crm.py)), and 60 meeting notes.

The traps are built in on purpose: Northwind Foods and Northwind Freight, a hotel and a marina both called Harbor Point, a school district and its foundation, a contact whose CRM record still shows the old employer, accounts with two open deals, internal meetings, and prospects that are not in the CRM yet.

Each note starts as a scenario designed in code: who attended, which account and opportunity, what changed, and the date phrase for the next step. gpt-4.1 writes the note from the scenario, and the scenario is the label. Checks in code confirmed that every date phrase, amount and name is in the note and no other account is named. The 32 hard-case notes were also read by hand. Writing all 60 cost $0.12.

## What changed after the first run

The first run linked 92% of notes and got the stage right only 63% of the time. Reading every error led to four changes, all kept in the history ([`results/history/`](results/history/)):

* **A label was defined wrong.** For prospects not in the CRM, the label said "no opportunity". The model said "new opportunity", which is more useful. The label definition was fixed and the change is recorded in each note's `audit` field.
* **The scoring was unfair.** The first stage of a brand-new opportunity is a setup choice, not an update, so it is no longer scored.
* **The prompt mixed plans with outcomes.** "We will send a contract next week" was read as Negotiation. The prompt now says to judge what the meeting decided, not the next step. A new check also blocks a stage that skips a step.
* **"No change" written as the current value.** The model often repeated the CRM's stage or amount. Code now drops values equal to what the CRM already has.

## Limitations

* **Synthetic notes are cleaner than real ones.** They name the customer more often than a hurried salesperson would. Real notes would push more cases to review.
* **Same model family wrote and read the notes.** That can make the notes easier for gpt-4.1 to read.
* **60 notes.** Good for finding failure modes, small for exact rates.
* **Next step text is not scored**, only its date. Stage and amount are scored exactly.

## Run it

```bash
git clone https://github.com/rodrigoreisbr-tech/meeting-notes-to-crm && cd meeting-notes-to-crm
uv venv -p 3.11 && uv pip install -e ".[dev]"

.venv/bin/pytest -q                  # 15 offline tests, no API key
.venv/bin/notes2crm report           # recompute every metric from the saved model outputs, no API key

export OPENAI_API_KEY=...            # only for the commands below
.venv/bin/notes2crm link examples/note-036.txt --date 2027-01-13
.venv/bin/notes2crm eval             # both models on all 60 notes (about $0.27)
.venv/bin/notes2crm generate         # rebuild the CRM and the notes (overwrites data/)
```

CI runs the linter and the tests, and recomputes `results/latest.*` from the saved outputs to prove the published numbers match the data.

## Project layout

```
src/notes2crm/
  crm.py          fictional CRM (accounts, contacts, opportunities, stages)
  candidates.py   step 1: account search with explainable signals
  agent.py        steps 2 to 5: prompt, checks, routing, changeset, plus the rules-only baseline
  dates.py        relative date phrases resolved in code
  evaluate.py     metrics per case type, routing precision, threshold sweep
  generate.py     scenario design and note writer
data/             crm.json, notes.jsonl (note + label + audit)
results/          latest.md / latest.json, raw model outputs, first-run history
```

## Why this exists

At work I built a private version of this: meeting notes turned into CRM activities linked to the right contact and opportunity. This repo shows the same problem in the open, with invented data and a labeled test set, so every claim can be checked. The pattern (cheap deterministic retrieval, model proposes, code checks, people approve the risky part) works for any "AI updates a system of record" job.

---

Built by [Rodrigo Reis](https://github.com/rodrigoreisbr-tech). MIT license. · More projects and case studies at [godatablue.com](https://www.godatablue.com/en/projects/)
