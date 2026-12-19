---
id: ADR-006
title: Fraud signals come from explained rules over stored facts, not from a model trained on the public fraud labels
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
date: 2026-12-16
sources:
  - docs/adr/ADR-049-fraud-signals.md (candidates with reasons, never verdicts; an investigator's case holds payment)
  - docs/adr/ADR-123-late-reporting-signal.md (late reporting is shown, not a signal)
  - docs/adr/ADR-124-datagen-v2-public-mapping.md (the public rows relocated to India, labels kept as ground truth)
  - docs/adr/ADR-145-shared-account-and-phone-signal.md (shared accounts and phones)
  - PLAN.md section 7.1 (in Japanese; Mendeley's fraud share by hobby, chess 83% and cross-fit 74% against 25% overall, and 61% of Major Damage claims, counted on the CSV on 2026-12-12; not re-run for this record, the CSV is outside git)
  - evidence/datagen-v2/metrics.md (the rules against the public labels, lift 0.93 on Kaggle; naive baselines 1.32 and 1.42)
  - docs/weaknesses.md W118, W159, W161
revisit_when: Labelled Indian claims from an insurer's investigation unit are available, with enough confirmed fraud per scenario to train and test a model on held-out claims
approved_in: "Owner in the PM chat on 2026-12-19 (about 06:45 IST) approved the recommendation: option 1, as built, with option 3 once labelled cases exist."
---

## Context

PLAN.md section 3 listed "fraud detection by rules and a graph, not a trained model" as
candidate 006; it was never written as its own record, and the reasons sit in ADR-049,
ADR-123, ADR-145 and PLAN.md 7.1 (in Japanese). The two public datasets carry fraud labels
(Kaggle 15,420 rows at 6.0% fraud, Mendeley 1,000 rows at 24.7%), so a panel will ask why
no model was trained on them.

## Options

1. **Rules over stored facts, each signal a candidate with its reason (recommended, and
   what is built).** Photo reuse, an estimate above market rates, a payee change before
   settlement, an account or phone shared with other people (ADR-049, ADR-145). Buys:
   every signal names the facts that raised it, which an investigator and a regulator can
   follow; the rules run with the model down; each rule has tests; a signal is never a
   verdict (red line 2). The stored-fact rules run with the model down (ADR-051); the
   comparison of photo damage with the estimate needs the model and is evidence for the
   adjuster, not a signal (ADR-146). Costs: a rule finds only the pattern it was written for; its
   precision and recall on real fraud are unknown, and on our data they are exact by
   construction (W118).
2. **A classifier trained on the public labels (gradient boosting on the tabular
   columns).** Buys: a fraud score for every claim and a measured AUC on held-out rows.
   Costs: the labels are US claims of the 1990s and US policies (W159), with patterns that
   would not transfer and should not be used (in Mendeley 83% of chess players and 74% of
   cross-fit players are labelled fraud, against 25% overall). Something can be learned:
   naive baselines on the public columns already beat the base rate (lift 1.32 and 1.42 on
   Kaggle, 2.45 for major damage on Mendeley; W161). The objection is transfer and fairness:
   a model's reasons would be features like hobby or fault, not facts an investigator can
   check on the claim; a score acts like a verdict on the claimant; and the columns it would
   learn from are not the facts the app stores (photos, estimates, payee history).
4. **A model score used only to order the investigator's queue behind the rules, or graph
   link analysis across claims.** Buys: no score shown as a verdict; finds rings the
   exact-match rules miss. Costs: the same lack of Indian labels for the score; ADR-145's
   shared-account rule is exact-match linking, not a graph, and a graph needs its own
   thresholds measured on real data.
3. **Rules now, a model later on the investigators' own confirmed cases.** Buys: the same
   as option 1 today, with a path to learning from real outcomes. Costs: needs a labelled
   Indian history first, and a decision on how a score is shown without becoming a verdict.

## Recommendation

Option 1, as built, with option 3 as the path once an insurer's labelled cases exist
(revisit_when). The rules are not presented as a fraud detector: against the Kaggle labels
their lift is 0.93, but that is uninformative by construction (they fire where the
generator injected scenarios, and the public rows have no photos, estimates or payee
history, W161). The rules are there to put specific, explainable
patterns in front of an investigator, not to estimate fraud.

## Decision

Accepted by the owner on 2026-12-19: option 1, as built, with option 3 as the path once an
insurer's labelled cases exist (the recommendation above). `revisit_when` stands.

## Consequences

- No fraud score or probability is shown anywhere; the business case does not use the
  measured precision as a fraud benefit (W118).
- New patterns are added as rules with their own tests and ADR (as ADR-145 did); late
  reporting stays information for the adjuster, not a signal (ADR-123).
- The public labels are used to check the pipeline at volume and to report the rules'
  lift honestly, never to train.
