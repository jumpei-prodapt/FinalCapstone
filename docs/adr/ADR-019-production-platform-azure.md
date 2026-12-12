---
id: ADR-019
title: Production runs on Azure in India; LLM inference goes through OpenAI's India residency
importance: high
criteria: [external_commitment]
decided_by: human
status: accepted
date: 2026-12-12
approved_in: Owner in chat on 2026-12-12
sources:
  - https://www.mondaq.com/article/1858412/data-localisation-in-the-indian-insurance-sector (IRDAI keeps policy and claim records in data centres in India; owner's research)
  - https://www.crnasia.com/india/news/2026/openai-brings-api-inference-residency-to-india-addresses-enterprise-data-localisation-needs (OpenAI India inference residency)
  - https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/models-sold-directly-by-azure-region-availability (no India-only data zone listed; owner's research)
  - https://aws.amazon.com/blogs/machine-learning/introducing-india-cross-region-inference-for-openai-gpt-5-6-models-on-amazon-bedrock/ (alternative considered; checked 2026-12-12)
revisit_when: Azure OpenAI offers GPT-6 models in an India region, OpenAI changes its residency terms, or the legal reading of pseudonymised data changes
---

## Context

IRDAI keeps policy and claim records in data centres in India, and the main DPDP duties
apply from about 2027-05. This project does not deploy to a cloud (AGENTS.md non-goals);
this decision fixes the production target that the design, the cost model and the other
decisions assume.

## Options

- Azure in India with Azure OpenAI: one vendor, but GPT-6 availability in an India region is
  unconfirmed and no India-only data zone is listed.
- AWS in India with Bedrock's India profiles: gpt-5.6 Terra and Luna are confirmed
  in-country, but on another cloud.
- Azure in India, with LLM inference through OpenAI's own India residency.

## Decision

Azure India regions (Central India, South India) for compute, PostgreSQL with pgvector
(Azure Database for PostgreSQL), object storage and keys (Key Vault holds the token pepper
and the vault key). Embeddings and OCR run on our own compute there. The only external
processor is OpenAI, through its India inference residency with zero data retention
(ADR-010). The owner chose Azure as the cloud.

## Consequences

- Data and processing stay in India, provided OpenAI's residency covers inference as
  announced.
- Two vendors to contract with (Microsoft and OpenAI), including a data processing agreement
  with OpenAI.
- To confirm: the PostgreSQL and pgvector versions Azure offers (they bound the version
  choice), Azure Document Intelligence in India as the production OCR, and the network path
  from Azure to OpenAI's India endpoint.
