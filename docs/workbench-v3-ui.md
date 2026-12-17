# Workbench UI: Copilot V3 adapted to Streamlit

The English Copilot V3 mock is the visual and interaction reference. The actual
workbench reads live responses from the existing API, rather than replaying the
mock's outcomes. Launch from the repository root with `make demo`.

| Design choice | Implementation |
| --- | --- |
| [Split views](https://developer.apple.com/design/human-interface-guidelines/split-views) and [layout](https://developer.apple.com/design/human-interface-guidelines/layout) | Use the existing sidebar for top-level destinations. Keep the claim identity and status visible above Assessment, Evidence, Investigation, and Audit. Copilot can sit beside the claim or open as a right-side dialog. |
| [Typography](https://developer.apple.com/design/human-interface-guidelines/typography) and [color](https://developer.apple.com/design/human-interface-guidelines/color) | Neutral light and dark surfaces, 18 px base text, blue for the main action, and a named claim status so color is not needed to interpret it. Theme: [config.toml](../.streamlit/config.toml). |
| [Buttons](https://developer.apple.com/design/human-interface-guidelines/buttons) and [accessibility](https://developer.apple.com/design/human-interface-guidelines/accessibility) | Use labeled native controls and a prominent Ask action. Suggested questions prefill the editable form; only Ask submits it. A change of claim or demo user clears any draft. |

This is a web adaptation, not a native macOS or iOS app. Streamlit's adjacent
Copilot column scrolls with the claim; its dialog is modal and nearly full-width
on narrow screens. It is not a system sheet. The original V3's work-queue
illustration and simulated transitions are not new capabilities of the live UI.
First notice before estimate/payee remains a proposed design (ADR-131); do not
present the mock's intake as a live feature.

Authorization, privacy controls, financial rules, the claim lifecycle, and all API
routes are unchanged. The panel uses existing role/claim isolation and citations.

## Browser checks

Checked in Chrome at 1440 and 390 CSS pixels. The primary Copilot entry control
measured 45 CSS pixels high; its label-to-background contrast was 6.67:1 in light
and 5.34:1 in dark. The 390 px viewport had no page-level horizontal overflow.
Arrow keys moved between claim tabs and a suggested question did not submit until
Ask was pressed. This is a check of the demo path, not a complete accessibility
audit; VoiceOver and native Apple behaviors were not tested.

## The HTMX web UI against the V3 mock (ADR-151, third revision)

`web/` reproduces the V3 Copilot mock's layout and flow on the live API (the owner's
answer on 2026-12-17: every UI-only item and a Japanese/English switch; API additions
on hold). The mock itself is kept outside the repository and nothing of it is copied:
the icons and the CSS are our own. Build: built in `web/`. API gap: needs the API to
change, recorded in `docs/weaknesses.md`. Mock only: a simulation in the mock, not built.

| Mock element | web/ | Status |
| --- | --- | --- |
| Sidebar: work queue, claim details, approval queue with counts; selected claim | `base.html`; counts from `GET /claims` and the payments already read | Built |
| Top bar: breadcrumb, synthetic-data pill, role menu | `base.html`; the menu posts `/identity` and returns to the same page | Built |
| Demo guide, current app gaps, footer legend | `/guide`, `/gaps` (static) | Built |
| Language: English wording with Japanese subtitles | the same by default, plus an EN / 日本語 switch kept in the web session (`web/i18n.py`) | Built |
| Reset demo | `make demo` reseeds | Mock only |
| Work queue: intro, first-notice card, continue card, filters, search, columns | `worklist.html`; *Reported* in place of *Updated* (W309) | Built |
| Intake channel on queue, header, documents | — | API gap (W308) |
| Unlinked documents banner, document-only intake | — | API gap (W310) |
| Register an incident: sections and "Information to capture" | `intake.html`; the API's field set (W313) | Built (layout) |
| Duplicate check asked before registration | the API answers `created: false`; not asked first | API gap (W313) |
| Claim header, stage bar, hero card | `claim_frame.html`, `claim_details.html`; the API's blurred photo, not an illustration; the stage bar is a label read from the API's states | Built |
| Three tabs (intake documents, coverage and evidence, payment status) | the same three, every other tab under *More* | Built |
| Documents with OCR state | `tab_documents.html` | Built |
| Receive replacement copy | — | Mock only |
| Next action, assessment and payment summary, more box | `next_action.html`, `claim_summary.html`, `more_box.html`; "switch to" posts `/identity` | Built |
| Confirm evidence and continue; stale assessment banner | — | API gap (W311) |
| Document access: refused and audited | open by id on the documents tab | Built |
| Unclassified documents held | — | API gap (W314) |
| Approval per claim: amounts and bars, rationale with the clause, status, confirm box | `/claims/{id}/approval`, `approval_body.html`; `<progress>` bars | Built |
| Approval bound to the payee version seen; ledger id | the API binds the version at approval and checks it at execution | API gap (W312) |
| Simulate a payee change after viewing | — | Mock only |
| Payee change: three-step timeline | `tab_payee.html`, read from the payee history | Built |
| Fraud screen; dismiss a signal; close a case as cleared | `fraud.html`, `tab_investigation.html`; the API's routes and reason codes | Built |
| Detect duplicate photo (demo) | the real fraud check | Mock only |
| Audit history page | `/claims/{id}/history` | Built |
| Copilot drawer: open, pin, close, chips, turns kept across tabs, citations beside the conversation | `copilot_panel.html`; CSS only, no script of ours | Built |
| Copilot conversation across screens | — | Not built (W315) |
| Offline canned replies | live API; held `llm_unavailable` without a key | Mock only |
| Narrow screens: drawer as a sheet, sidebar as a menu | CSS rules | Built, not checked in a browser (W316) |
