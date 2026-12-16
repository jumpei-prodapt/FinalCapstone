# Workbench walk of Q1–Q6 (2026-12-14)

Freshly seeded demo (`scripts.demo.seed`), API and workbench on 127.0.0.1, no `OPENAI_API_KEY`.
Click paths and per-question results: `docs/demo-script.md`.

| File | What it shows |
|---|---|
| `q5-audit-trail.jpg` | claims_manager's audit trail for CL-30418 after the ₹4.2 lakh payout: excess reason required, routed to senior_adjuster, self-approval and authority-limit refusals, execution refused `approval_required` |
| `q3-approval-voided.jpg` | CL-30877 after the payee change: the earlier approval invalid with `payee_changed`, payout proposed, not executed |
| `q6-garage-refused.jpg` | garage_partner refused the medical report (`restricted_document`) and pointed to `injury_desk` |

Screenshots are masked: claimant and payee values appear only as tokens; no reveal was open.

## Trace log (2026-12-15)

Freshly seeded demo, no `OPENAI_API_KEY`, then a scripted walk of CL-30418 through the API
(extraction, coverage, damage, recommendation, a payout refused for self-approval, approved
and executed, and a garage refused the audit trail), viewed as `claims_manager`. Times are
UTC; the dates in the captures are the demo machine's clock.

| File | What it shows |
|---|---|
| `trace-claim-timeline.jpg` | CL-30418 from intake to the executed payout: request spans with duration and status, the model-call spans held `llm_unavailable`, and the audit rows between them |
| `trace-security-events.jpg` | Refusals and payout decisions across claims |

No token counts appear: no model was called.

## Copilot panel (ADR-130, 2026-12-16)

Freshly seeded demo, API and workbench on 127.0.0.1, no `OPENAI_API_KEY`, viewport
1440×900, as `adjuster_a` on CL-30418. Both captures are cropped to the panel, so no claim
field is in them.

| File | What it shows |
|---|---|
| `copilot-panel-pinned-held.jpg` | The panel pinned as the right column: the stateless note, the question, and the answer held `llm_unavailable` with the API's reason (no model key, nothing stored) |
| `copilot-panel-dialog.jpg` | The same panel unpinned, as the right-side dialog |

The walk found one defect that the AppTest suite did not: *Unpin* and *Close* changed only
the panel (a fragment rerun), not the screen's layout. Fixed in the same pull request; the
walk was repeated after the fix. Answers with citations and proposals were not walked in
the browser: they need the key (W192). They are covered by
`tests/integration/test_copilot_panel_ui.py` with a scripted model.
