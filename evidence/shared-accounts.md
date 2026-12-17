# Shared bank accounts and phones across claims (E29, ADR-145)

Measured 2026-12-16 on branch `task/shared-account-signal`. All data here was written by
us (generators v1 and v2), including what counts as "shared": the precision and recall
below say the rule finds what the generator injected, not that it finds real fraud.

## The rule

`POST /claims/{id}/fraud-check` raises (ADR-145, `app/fraud/rules.py`, `app/fraud/service.py`):

- `shared_bank_account` when a payee account the claim names (the intake version and every
  change request not closed as `verification_failed` or `declined`) is named by **one or
  more** other people's claims;
- `shared_phone` when the claimant phone given at intake is the claimant phone of **two or
  more** other people, counted by licence (one person filing twice counts once).

"Another person's claim" differs in policy **and** licence; the name is not used (anyone
can type it, and it is not checked, W211). Tokens are compared, never clear values. `linked_claims` lists those claims; the signal rejects nothing.
Like every open signal it makes the recommendation `refer_to_investigation` and, since
ADR-155 (2026-12-17), holds payout execution (`open_fraud_signal`) until an investigator
dismisses it with a reason code (`known_relationship` for a family or a joint account).
A third person naming the same account opens it again (section 4).

## 1. Tests (the requirement id)

`FRAUD-SHARED-ACCOUNT-OR-PHONE`, functional gate:
[tests/acceptance/test_fraud_shared_values.py](../tests/acceptance/test_fraud_shared_values.py)
(an account on one other person's claim links both; a phone needs two other people; the
same policy or licence is the same holder, the same name is not; one other person filing
twice is one person for the phone; no token or canary value in the reply,
the log events or the audit rows of the check). Also
[tests/integration/test_fraud_shared_values.py](../tests/integration/test_fraud_shared_values.py)
(a pending change to another person's account links, a refused one does not; the signal
gives `refer_to_investigation` citing it; the ten fixture claims raise no shared signal) and
[tests/unit/test_fraud_shared_rules.py](../tests/unit/test_fraud_shared_rules.py).

## 2. The demo seed (Q1, Q2)

```bash
DEMO_DIR=$(mktemp -d) uv run python -m scripts.fraud_demo_check
```

([scripts/fraud_demo_check.py](../scripts/fraud_demo_check.py): seeds the demo into the
given folder, never `data/demo/`, then replays Q1 and the Q2 batch as an adjuster.)

| Question | Before (docs/demo-script.md) | Measured with the rule |
|---|---|---|
| Q1 CL-30418 | `standard_review`, reserve ₹1,79,000.00 | `standard_review` (four `stage_not_checked`), reserve ₹1,79,000.00 |
| Q2 batch | 10 claims checked, 4 signals on 4 claims | 10 claims checked, 4 signals on 4 claims (photo reuse CL-30502, inflated estimate CL-30611 to 30613); no shared signal |

The demo's claims are one claimant on one policy (data generator v1), so sharing among them
is the same holder and raises nothing. The demo therefore does not show the new rule; the
acceptance test and section 3 do. Showing it live would need a second claimant in the seed
(`scripts/demo/` was out of scope for this change).

The same command (ADR-155, 2026-12-17, branch `task/fraud-execution-hold`) also walks one
signal's life on CL-30502 and printed: a payout of ₹50,000 proposed (201) and approved by
a senior adjuster (200); execution 409 `held` `open_fraud_signal` (the `photo_reuse`
signal, found by the check that execution ran); an adjuster's dismissal 403 `role`; the
investigator's dismissal with `evidence_explained` 201, no signal left open; execution 200
`paid`; the recommendation `standard_review` (three `stage_not_checked`, no
`fraud_signal_open`). Q1 and Q2 printed the same as the table above. The shared-account
case is not in the demo seed (one holder); it is walked in the tests of section 4.

## 3. The v2 set (19,020 claims)

```bash
uv run python -m scripts.datagen.v2                      # regenerate (seed 20261215, ~30 s)
uv run python -m scripts.datagen.v2.measure_shared       # offline: the app's rule on the files
uv run python -m scripts.datagen.v2.load                 # through the API (fake model)
uv run python -m scripts.datagen.v2.measure_shared --signals data/volume_v2/signals.jsonl
```

What the generator injects as shared (`scripts/datagen/v2/scenarios.py`): 30 staged rings
of four claimants, each ring giving one phone (120 claims); and in the flood surge, 30 claims
whose payee is one of six accounts (two of them the canary accounts of
`eval/canaries.json`). These 30 are labelled `shared_bank_account` but are not in the flood
scenario's 140 expected alerts, so that figure is unchanged. Nothing else was meant to share.

Two measurements, the same numbers. **Offline**: `measure_shared` applies the app's rule
module (`app.fraud.rules`) to tokens it computes from the generated files with the app's
tokenizer; it does not go through the API or the database. **Through the app**: `load`
filed all 19,020 claims through the API (fake model, SQLite, 15 min 15 s on this laptop),
ran `POST /claims/{id}/fraud-check` on every claim after all were filed, and
`measure_shared --signals` read the signals the app stored.

| Code | Injected (truth) | Flagged | Flagged and injected | Precision | Recall |
|---|---:|---:|---:|---:|---:|
| `shared_bank_account` | 30 (flood surge, six accounts) | 42 | 30 | 0.714 | 1.000 |
| `shared_phone` | 120 (30 staged rings of four) | 118 | 118 | 1.000 | 0.983 |

- Claims with either code: 160 of 19,020. All signals of the run: inflated estimate 622,
  photo reuse 190, payee change before settlement 135, shared phone 118, shared bank
  account 42.
- Flood surge: 170 of its claims are flagged, its 140 expected alerts (photo reuse,
  inflation, payee change) and the 30 shared-account members. The generator labelled the 30
  but left them out of its expected list: they are scenario members, not false positives.
- Staged accident: all 120 are flagged, 118 by `shared_phone` and the 2 canary-identity
  members by `shared_bank_account` only (see below).
- The fraud checks of all 19,020 claims took 182.8 s (191.3 s in the run of 2026-12-15
  without this rule; one run each, on a laptop doing other work: no slowdown seen, not a
  benchmark). The leak scan of the app log and the database found 0 of the 211,245
  generated values (positive control: 200,653 hits in the generated claims file).

What falls outside the injected truth:

- **The twelve canary-identity claims** (`evidence/datagen-v2/sample/`, two per scenario
  and two in none) share one claimant and one licence on twelve policies, so among
  themselves they are one holder and raise nothing. But the generator also gave the two canary accounts to ten flood
  claims of other people, so all twelve really share an account with other people's
  claims and are flagged `shared_bank_account`. Against the labels that is 12 false
  alerts (two outside any scenario); against the rule they are true shares made by the
  generator.
- **Two staged-ring members are missed**: both are canary-identity claims, which the
  generator left with the canary phone instead of the ring's phone. They share no phone
  with their ring. They sit in two different rings (staged03, staged22), so each of those
  rings still has three members giving one phone, two other people each: 118, not 116.
- No other claim was flagged: the generator's random accounts and phones did not collide.

What this cannot show:

- Whether the thresholds or the definition of a person are right. Every variant considered
  in ADR-145 (pair or three, the name used or not, the licence used or not) flags the same
  160 claims, because the generator makes no families, no pairs, no name typos and no ring
  that reuses a name or a licence. The thresholds are a judgement on costs
  this data does not contain.
- Power on real fraud: the public fraud labels (Kaggle, Mendeley) carry no account or phone,
  and the injection ignores them, so precision against those labels would measure the
  injection, not the rule. It is not reported.
- How many honest claims real sharing would refer (families, joint accounts, household
  phones, cashless garages: W225, W226).

## 4. Dismissal (ADR-155, 2026-12-16)

The honest family of "The rule" is cleared by an investigator, not by changing the rule:
`POST /claims/{id}/fraud-signals/{signal_id}/dismissal` with `known_relationship`.
[tests/acceptance/test_fraud_dismissal.py](../tests/acceptance/test_fraud_dismissal.py)
walks it: CL-30418 and another person's claim share one account; after the dismissal a
fully checked claim is `fast_track` again. Since the second part of ADR-155,
[tests/acceptance/test_fraud_auto_check.py](../tests/acceptance/test_fraud_auto_check.py)
walks the money: the payout is held with `open_fraud_signal`, paid after the dismissal,
and held again when a third person names the same account. A later check stores the same candidate again
and it stays dismissed; a third person naming the same account links a claim the
dismissal never saw, and the new signal is open again. Only an investigator who took no
step of the claim's payouts or payee changes may dismiss
([tests/access_negative/test_fraud_dismissal.py](../tests/access_negative/test_fraud_dismissal.py)).
Not measured: how many honest claims real sharing would send to an investigator, or how
long they wait (W226, W292).
