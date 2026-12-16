"""Photos (写真): each photo blurred by the API's redactor (plates and faces), the damage
the model read from the blurred photos, and the garage estimate lines beside it. Q1.

The original is shown only after a reveal: an audited API call for an entitled role with
a purpose code. The damage run calls the model and is held without OPENAI_API_KEY.
"""

from __future__ import annotations

import streamlit as st
from workbench import client, damage_estimate, messages, widgets
from workbench.identity import NO_REVEAL, may_reveal
from workbench.money import rupees

PURPOSES = ["fraud_investigation", "payment_dispute", "regulatory_request"]

st.title("Photos 写真")
st.caption("Blurred by default. The model only ever sees the blurred copy.")
claim_id = widgets.claim_picker("photos_screen_claim")
if claim_id is None:
    st.stop()

docs = client.get(f"/claims/{claim_id}/documents")
photos = []
if messages.show(docs, "Documents"):
    photos = [d for d in docs.body if d.get("kind") == "photo"]
    if not photos:
        st.info("No photos on this claim.")

columns = st.columns(3)
for index, photo in enumerate(photos):
    document_id = photo["document_id"]
    with columns[index % 3]:
        image = client.call("GET", f"/documents/{document_id}/image", want_bytes=True)
        if image.ok and image.content:
            st.image(image.content, caption=f"{document_id[:8]} (blurred)")
        else:
            messages.show(image, "Blurred photo")

with st.expander("Reveal an original photo (entitled roles, audited)"):
    if not may_reveal():
        st.caption(NO_REVEAL)
    elif photos:
        chosen = st.selectbox("Photo", [p["document_id"] for p in photos], key="reveal_photo")
        purpose = st.selectbox("Purpose", PURPOSES, key="reveal_purpose")
        if st.button("Reveal original", key="reveal_original"):
            original = client.call(
                "POST",
                f"/documents/{chosen}/original",
                json_body={"purpose": purpose},
                want_bytes=True,
            )
            if original.ok and original.content:
                st.image(original.content, caption="Original (revealed; audited)")
            else:
                messages.show(original, "Reveal original")

st.subheader("Damage read from the photos")
if st.button("Assess damage from photos", key="run_damage"):
    run = client.post(f"/claims/{claim_id}/damage")
    if messages.show(run, "Damage"):
        st.session_state[f"damage:{claim_id}"] = run.body
    else:  # a held or refused run must not leave an older result looking current
        st.session_state.pop(f"damage:{claim_id}", None)
damage = st.session_state.get(f"damage:{claim_id}")
if damage:
    widgets.table(
        [{"photo": p["document_id"][:8], **d} for p in damage["photos"] for d in p["damages"]],
        ["photo", "part", "type", "severity"],
    )
else:
    st.caption("Not assessed in this session yet (the damage run needs the model).")

damage_estimate.show(damage, claim_id)  # ADR-146: the damage compared with the estimate lines

st.subheader("Garage estimate lines (from the reserve basis)")
rec = client.get(f"/claims/{claim_id}/recommendation")
if rec.ok and rec.body.get("reserve"):
    reserve = rec.body["reserve"]
    st.markdown(f"Garage estimate total {rupees(reserve['estimate_total'])}")
    widgets.table(
        [
            {
                "line": line["line_no"],
                "amount": rupees(line["amount"]),
                "material": line["material"] or "—",
            }
            for line in reserve["lines"]
        ]
    )
    st.caption(
        "Compare each damaged part with an estimate line: a line with no matching damage in "
        "the photos is a question for the surveyor, not a finding."
    )
elif rec.detail == "recommendation_not_found":
    st.caption("Compute the recommendation on the Claim screen to see the estimate lines.")
else:
    messages.show(rec, "Recommendation")
