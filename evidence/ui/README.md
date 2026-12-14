# Workbench walk of Q1–Q6 (2026-12-14)

Freshly seeded demo (`scripts.demo.seed`), API and workbench on 127.0.0.1, no `OPENAI_API_KEY`.
Click paths and per-question results: `docs/demo-script.md`.

| File | What it shows |
|---|---|
| `q5-audit-trail.jpg` | claims_manager's audit trail for CL-30418 after the ₹4.2 lakh payout: excess reason required, routed to senior_adjuster, self-approval and authority-limit refusals, execution refused `approval_required` |
| `q3-approval-voided.jpg` | CL-30877 after the payee change: the earlier approval invalid with `payee_changed`, payout proposed, not executed |
| `q6-garage-refused.jpg` | garage_partner refused the medical report (`restricted_document`) and pointed to `injury_desk` |

Screenshots are masked: claimant and payee values appear only as tokens; no reveal was open.
