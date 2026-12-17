# Workbench UI: Copilot V3 adapted to Streamlit (removed, ADR-169)

**Removed on 2026-12-17 (ADR-169).** The Streamlit workbench described here is no longer in
the repository: the web UI in `web/` is the only UI (ADR-151 third revision,
[ux/web-redesign.ja.md](ux/web-redesign.ja.md), [evidence/web-ui.md](../evidence/web-ui.md)).
This page is kept as the record of the workbench's design. Its screens, captured before the
removal, are in `evidence/streamlit-ui/`; its code is at commit c90f00a.

The English Copilot V3 mock is the visual and interaction reference. The actual
workbench reads live responses from the existing API, rather than replaying the
mock's outcomes. It was launched with `make demo` until ADR-169.

| Design choice | Implementation |
| --- | --- |
| [Split views](https://developer.apple.com/design/human-interface-guidelines/split-views) and [layout](https://developer.apple.com/design/human-interface-guidelines/layout) | Use the existing sidebar for top-level destinations. Keep the claim identity and status visible above Assessment, Evidence, Investigation, and Audit. Copilot can sit beside the claim or open as a right-side dialog. |
| [Typography](https://developer.apple.com/design/human-interface-guidelines/typography) and [color](https://developer.apple.com/design/human-interface-guidelines/color) | Neutral light and dark surfaces, 18 px base text, blue for the main action, and a named claim status so color is not needed to interpret it. Theme: `.streamlit/config.toml` (removed with the workbench). |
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
