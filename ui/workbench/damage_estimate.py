"""The photos screen's comparison of the damage seen with the estimate lines (ADR-146).

It shows the `estimate_comparison` of the damage run the screen holds for the claim: one
row per estimate line (line number and amount, never the item name), and the damage seen
on parts no line covers. It is evidence for the adjuster, not a finding; a held run has
no comparison, and without OPENAI_API_KEY every run is held.
"""

from __future__ import annotations

from typing import Any

import streamlit as st

from workbench import widgets
from workbench.money import rupees

OUTCOMES = {
    "seen_in_photos": "Seen in the photos",
    "not_seen": "Not seen in these photos",
    "unclear": "Unclear",
    "no_visible_part": "Not visible in a photo (labour or a hidden part)",
}
WHY_UNCLEAR = {
    "C1": "item not in the comparison table",
    "C4": "damage seen on a part the model could not name",
}
CHECKS = {
    "replace_for_minor_damage": "Replaced, but only minor damage seen: could it be repaired? "
    "(a question for the surveyor)",
}


def show(damage: dict[str, Any] | None) -> None:
    st.subheader("Damage compared with the estimate")
    comparison = (damage or {}).get("estimate_comparison")
    if not comparison:
        st.caption(
            "No comparison yet: it comes with a completed damage run. Without OPENAI_API_KEY "
            "the run is held, and a held run gives no comparison."
        )
        return
    if comparison["status"] == "no_estimate":
        st.info("This claim has no itemised estimate, so there are no lines to compare.")
    else:
        widgets.table(
            [
                {
                    "line": line["line_no"],
                    "amount": rupees(line["amount"]),
                    "in the photos": OUTCOMES.get(line["outcome"], line["outcome"])
                    + (f" ({WHY_UNCLEAR[line['rule']]})" if line["rule"] in WHY_UNCLEAR else ""),
                    "parts seen": ", ".join(line["parts"]) or "—",
                    "severity seen": line["severity_seen"] or "—",
                    "question": CHECKS.get(line["check"] or "", "—"),
                }
                for line in comparison["lines"]
            ],
            ["line", "amount", "in the photos", "parts seen", "severity seen", "question"],
        )
    st.markdown("**Damage seen with no estimate line**")
    widgets.table(comparison["seen_without_estimate_line"], ["part", "severity"])
    st.caption(
        "Evidence for the adjuster, not a finding: it changes no recommendation, reserve or "
        "claim status. Lines are matched to parts by a fixed table "
        f"({comparison['table_version']}); how well the model names parts on real photos is "
        "not measured."
    )
