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
