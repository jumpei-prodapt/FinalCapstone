# The removed Streamlit workbench: its screens (E36, ADR-169)

The Streamlit workbench (`ui/`, port 8501) was the demo's UI in week 1 and the fallback
beside the HTMX web UI from ADR-151. ADR-169 removed it on 2026-12-17; these screenshots
are the record of what it looked like. The code is in the history: main at `c90f00a`
(2026-12-17, before the removal) still has it.

How they were taken (2026-12-17, about 16:00 IST):

- Own state: a fresh demo seed in `data/streamlit-shots/` (the loaders of
  `scripts/demo/seed.py`), never the running demo's `data/demo/`.
- Own API and workbench on free ports (8160, 8560), started with the launcher's own
  helpers; no `OPENAI_API_KEY`, so every model stage shows `held: llm_unavailable`.
- Google Chrome headless through Playwright at 1440×1000, then scaled to 1100 px wide and
  reduced to 128 colours to keep the files small.
- No reveal was clicked: identifiers are tokens, photos are the blurred copies.
- Each page was scanned for every value in `eval/canaries.json` before the screenshot
  (none found), and each image was looked at by eye: no clear personal, bank, plate or
  VIN value is visible. The location and description on the claim are the synthetic demo
  claim's.

| File | Screen | As | What it shows |
|---|---|---|---|
| [00-claim-overview.png](00-claim-overview.png) | Claim | adjuster_a | The claim overview card: status, incident, notice and policy age, estimate and reserve, masked identifiers closed |
| [01-claim-assessment.png](01-claim-assessment.png) | Claim → Assessment | adjuster_a | `standard_review` with each reason and its evidence, the stages, the reserve ₹1,79,000.00 |
| [02-claim-evidence.png](02-claim-evidence.png) | Claim → Evidence | adjuster_a | The documents (ids, kind, OCR status, pages) |
| [03-claim-investigation.png](03-claim-investigation.png) | Claim → Investigation | adjuster_a | Investigation cases (none on CL-30418), notes for the investigator only |
| [04-claim-audit.png](04-claim-audit.png) | Claim → Audit | adjuster_a | The API's refusal `role` (HTTP 403) for the audit trail |
| [05-copilot-pinned.png](05-copilot-pinned.png) | Claim, Copilot pinned | adjuster_a | The claim-scoped Copilot panel in the right column (ADR-130) |
| [06-copilot-unpinned-dialog.png](06-copilot-unpinned-dialog.png) | Claim, Copilot unpinned | adjuster_a | The same panel as a dialog |
| [07-coverage-checklist.png](07-coverage-checklist.png) | Coverage checklist | adjuster_a | *Run coverage check* held `llm_unavailable` without the key; nothing assumed covered |
| [08-photos.png](08-photos.png) | Photos | adjuster_a | The blurred photos (plates blurred), the reveal closed, the damage run not yet run |
| [09-approval-queue-payouts.png](09-approval-queue-payouts.png) | Approval queue → Payouts | adjuster_a | The waiting payout on CL-30877 and the proposal form |
| [10-approval-queue-payee-change.png](10-approval-queue-payee-change.png) | Approval queue → Payee change | adjuster_a | The payee history with the account as a token |
| [11-chat.png](11-chat.png) | Chat | adjuster_a | The copilot chat page and the document summary tab |
| [12-fraud-cases.png](12-fraud-cases.png) | Fraud cases | investigator | The batch counts before a run; signals described as leads, never findings |
| [13-trace-log.png](13-trace-log.png) | Trace log | claims_manager | CL-30418 from intake: names, times, codes and ids only |
| [14-ai-monitoring.png](14-ai-monitoring.png) | AI monitoring | claims_manager | The report: checks against thresholds with their sources |

The same scenes in the web UI: [../web-ui.md](../web-ui.md) (E33) and
`docs/demo-script.md`.

After the removal, `make demo` on a fresh seed (no key) starts the API and the web UI and
opens the web UI: [../web-ui/make-demo-web-ui.png](../web-ui/make-demo-web-ui.png)
(My work as `adjuster_a`, 2026-12-17).
