# Results (2026-12-17, 60 notes)

## Linking (account and opportunity both right)

| Case | rules only (domain + name + keyword) | gpt-4.1-mini | gpt-4.1 |
|---|---|---|---|
| clear | 16/16 | 16/16 | 16/16 |
| internal | 6/6 | 6/6 | 6/6 |
| lookalike | 0/6 | 6/6 | 6/6 |
| moved_contact | 3/3 | 3/3 | 3/3 |
| new_opportunity | 6/6 | 6/6 | 6/6 |
| personal_email | 0/6 | 5/6 | 6/6 |
| two_open_opps | 12/12 | 12/12 | 12/12 |
| unknown_account | 0/5 | 5/5 | 5/5 |
| **all** | **72%** | **98%** | **100%** |

## Fields, routing, cost

| Metric | gpt-4.1-mini | gpt-4.1 |
|---|---|---|
| Next-step date (code resolves the phrase) | 100% | 100% |
| Next-step date (model's own arithmetic) | 100% | 100% |
| Stage | 93% | 88% |
| Amount | 100% | 100% |
| Note fully correct (link + all fields) | 93% | 92% |
| Auto-applied (threshold 0.8) | 43% | 42% |
| Precision of auto-applied | 92% | 100% |
| Wrong notes sent to review | 2/4 | 5/5 |
| Lowest self-reported confidence (any note) | 0.90 | 0.95 |
| Mean confidence on wrong notes | 0.96 | 0.99 |
| Contact who changed employer detected | 3/3 | 3/3 |
| Contact changes proposed elsewhere (false alarms) | 0 | 0 |
| Cost per note | $0.00074 | $0.00377 |
| Latency p50 | 3.42s | 2.08s |

## Threshold sweep (auto rate / precision of auto)

| Threshold | gpt-4.1-mini | gpt-4.1 |
|---|---|---|
| 0.5 | 43% / 92% | 42% / 100% |
| 0.6 | 43% / 92% | 42% / 100% |
| 0.7 | 43% / 92% | 42% / 100% |
| 0.8 | 43% / 92% | 42% / 100% |
| 0.9 | 43% / 92% | 42% / 100% |
| 0.95 | 43% / 92% | 42% / 100% |
