# Load test: provider-side cross-check and rate limits

The load test ([load-test.md](load-test.md)) counts its own model calls and tokens from
the gateway's usage records (ADR-108). This page compares them with what the provider
recorded, and with the account's rate limits. The owner read both on the OpenAI dashboard
on 2026-12-15 (usage view filtered to the project's key, 1-minute buckets; limits page).
The screenshots stay out of the repository because they show the key and project ids;
only the numbers are copied here.

## 1. Tokens and requests: the provider against the test's own count

The real run started at 05:11:50 UTC and ended about 05:24 UTC (main 14357e9). The usage
view for 04:56–05:56 UTC also held a separate burst at 05:37–05:42 UTC (202 requests),
after the test, which is subtracted below. **The key is shared with other users** (W141),
so the provider's figures can include other people's calls.

| | Provider, 04:56–05:56 UTC | Provider, 05:36–05:51 UTC (not the test) | Provider, the difference | The test's own count (`evidence/load-test/real/summary.json`) | Provider minus test |
|---|---|---|---|---|---|
| Requests or model calls | 8,000 | 202 | 7,798 | 7,436 | +362 (+4.9%) |
| Input tokens | 9,300,066 | 294,355 | 9,005,711 | 8,689,636 | +316,075 (+3.6%) |
| Output tokens | 1,860,966 | 41,770 | 1,819,196 | 1,791,913 | +27,283 (+1.5%) |
| Total tokens | 11,161,032 | 336,125 | 10,824,907 | 10,481,549 | +343,358 (+3.3%) |

Reading: the provider recorded at most 3.3% more tokens and 4.9% more requests than the
test counted. The hour also holds small usage around 05:00 UTC, before the test, and
possibly other users' calls, so these are upper bounds of the test's undercount. Where the
difference comes from was not examined. At the provider's figure the LLM cost a claim
would be about ₹0.19 instead of ₹0.1846 [calculated: +3.3%]; the business case's
conclusion (LLM cost about 2% of human review, [business-case.md](../docs/business-case.md)
section 6.3) does not change.

Busiest minutes in the provider's view: about 1.09 million tokens at 05:14 UTC and about
0.85 million at 05:23 UTC.

## 2. Rate limits

| Limit for gpt-6-luna (account, read 2026-12-15) | Value | Busiest minute of the test | Share used |
|---|---|---|---|
| Requests a minute (RPM) | 30,000 | 770 model calls [measured, `model_calls.csv`] | 2.6% |
| Tokens a minute (TPM) | 180,000,000 | about 1.09 million [provider view, 05:14 UTC] | 0.6% |
| Images a minute (IPM) | 50,000 | not counted separately | — |

These are the published Grow-tier values for gpt-6-luna
([business-case.md](../docs/business-case.md) section 4.3); the dashboard's tier name was
not copied. No call was retried in the run (0.00%), consistent with limits far from
binding. The first bottleneck was the API's request threads, not the provider
([load-test.md](load-test.md), W139).

Headroom at 9.49 calls and 13,491 tokens a claim (estimated from the measured per-stage tokens, assuming 2 copilot questions and 5% of a summary a claim) [calculated]: RPM binds at
about 3,160 claims a minute and TPM at about 13,300, against the test's 100 a minute and
the 40,000-a-day average of 27.8. The limits are shared with every other user of the key
and, unconfirmed, possibly across models.
