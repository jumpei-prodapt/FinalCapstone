"""The photos screen's comparison of the damage seen with the estimate lines (ADR-146).

It shows the `estimate_comparison` of the damage run the screen holds for the claim: one
row per estimate line (line number and amount, never the item name), and the damage seen
on parts no line covers. It is evidence for the adjuster, not a finding; a held run has
no comparison, and without OPENAI_API_KEY every run is held.
"""

from __future__ import annotations

from typing import Any

import streamlit as st

from workbench import client, widgets
from workbench.money import rupees

OUTCOMES = {
    "seen_in_photos": "Seen in the photos",
    "not_seen_in_photos": "Not seen in these photos",
    "unclear": "Unclear",
    "no_visible_part": "Not visible in a photo (labour or a hidden part)",
}
WHY_UNCLEAR = {
    "C1": "item not in the comparison table",
    "C4": "damage seen on a part the model could not name",
}
CHECKS = {
    "replace_for_minor_damage": "Replaced, but only minor damage seen: could it be repaired? "
    "(rule of thumb, unmeasured; a question for the adjuster)",
}


def _same_estimate(claim_id: str, estimate_id: str | None) -> None:
    """Say whether the comparison and the reserve basis below read the same estimate."""
    if estimate_id is None:
        return
    rec = client.get(f"/claims/{claim_id}/recommendation")
    reserve = rec.body.get("reserve") if rec.ok and isinstance(rec.body, dict) else None
    if not reserve:
        st.caption(f"Compared with estimate {estimate_id[:8]}; no reserve basis to match yet.")
    elif reserve.get("estimate_id") == estimate_id:
        st.caption(
            f"Compared with estimate {estimate_id[:8]}, the same estimate as the reserve "
            "basis below."
        )
    else:
        st.warning(
            f"Compared with estimate {estimate_id[:8]}, but the reserve basis below is from "
            "another estimate: recompute the recommendation on the Claim screen."
        )


def show(damage: dict[str, Any] | None, claim_id: str) -> None:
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
                    "looked for": ", ".join(line["expected_parts"]) or "—",
                    "in the photos": OUTCOMES.get(line["outcome"], line["outcome"])
                    + (f" ({WHY_UNCLEAR[line['rule']]})" if line["rule"] in WHY_UNCLEAR else ""),
                    "parts seen": ", ".join(line["parts"]) or "—",
                    "severity seen": line["severity_seen"] or "—",
                    "question": CHECKS.get(line["check"] or "", "—"),
                }
                for line in comparison["lines"]
            ],
            [
                "line",
                "amount",
                "looked for",
                "in the photos",
                "parts seen",
                "severity seen",
                "question",
            ],
        )
        _same_estimate(claim_id, comparison["estimate_id"])
    st.markdown("**Damage seen with no estimate line**")
    widgets.table(comparison["seen_without_estimate_line"], ["part", "severity"])
    st.caption(
        "Evidence for the adjuster, not a finding: it changes no recommendation, reserve or "
        "claim status. Lines are matched to parts by a fixed table "
        f"({comparison['table_version']}); how well the model names parts on real photos is "
        "not measured. The model reports damage, not which parts a photo shows, so a part "
        "out of frame is also 'not seen in these photos'."
    )
