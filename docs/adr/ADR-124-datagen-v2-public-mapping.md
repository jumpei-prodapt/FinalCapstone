---
id: ADR-124
title: "Generator v2: one claim on its own policy per Kaggle row, the Mendeley rows as the 1,000 detailed policies, scenarios drawn without the public label, templates instead of an LLM"
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
approved_in: "Owner in chat in the datagen-v2 session on 2026-12-15, answering 「両方承認」 to the question 「ADR-123（案4）と ADR-124（推奨案）をこのチャットで承認しますか？」 (ADR-123 option 4 had first been chosen as 「案 4 で承認」 in the PM session)"
date: 2026-12-15
sources:
  - data/.audit/assignment.txt (git-ignored copy of the assignment; its Dataset table, read 2026-12-15)
  - "command: uv run python -m scripts.datagen.v2 (evidence/datagen-v2/manifest.json: counts, input digests, folder digests)"
  - scripts/datagen/v2/README.md (the column mapping)
revisit_when: The panel asks for a different reading of the dataset table, or a model key for document generation is available to the project
---

## Context

The assignment's dataset table asks for about 15,000 claims from the Kaggle CSV, about
1,000 policies and customers from the Mendeley CSV, about 1,500 photos with some reused,
five labelled scenarios with 100+ alerts each, about 1,000 documents ("generate with an
LLM; render some as scans") and 2,000 emails, about 100,000 records in all. The two CSVs
come from US insurers of the 1990s and 2010s and share no key; the counts we present
depend on how they are joined (W142).

## Options

1. **Kaggle rows as claims on their own policies, Mendeley rows as detailed policies with
   their customers and incidents** (chosen). Each source keeps its own grain: a Kaggle
   row is one claim with its policy's type, deductible and age; a Mendeley row is one
   policy, its holder and one incident. 15,420 + 1,000 claims, 1,000 detailed policies,
   plus the 2,600 flood claims. Both public labels stay usable.
2. **Kaggle claims spread over the 1,000 Mendeley policies.** Matches "15,000 claims, 1,000
   policies" literally, but gives every policy about 15 claims in a year, which makes
   claim-history checks meaningless and invents a join the data does not have.
3. **Scenarios placed on the claims the public label calls fraud.** The data would look
   more coherent, but the rules would then be measured against labels the injection chose:
   precision would be an artefact.
4. **Documents and emails written by an LLM**, as the table suggests. More varied text, but
   the owner holds the only key, the output is not reproducible from a seed, the cost is
   recurring, and nothing measured at volume depends on varied prose.

## Decision

Accepted by the owner on 2026-12-15 (see approved_in): option 1, scenarios drawn by the seeded generator
independently of the public label (not 3), and templates rather than an LLM (not 4). The
reason that decided it: every number the evaluation shows from this set must be
reproducible from the seed and must not be produced by our own choices of labels.

## Consequences

- We present 19,020 claims, 1,000 detailed policies with customers and 18,020 claim-level
  policy schedules, 1,500 photos, 1,000 documents and 2,000 emails, counted from the
  manifest, and say that the customers of the claim-level policies are synthetic only.
- The fraud rules measured against the public labels score about the base rate, because
  the rules read photos, estimates and payee history that the public rows do not have
  (W161). That result is shown, not hidden. On the Mendeley claims the scaled amounts make
  the inflation rule fire on 447 of 1,000: a property of the mapping, stated with the number.
- Documents and emails have little linguistic variety (W162); an LLM pass can be added
  later behind the gateway without changing the counts.
