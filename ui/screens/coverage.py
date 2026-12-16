"""Coverage checklist (補償チェックリスト): extracted facts and the coverage check, each
condition with its result, the policy clause it cites (wording version and pages), the
evidence page and the documents still missing. Q1.

Extraction and the coverage check call the model through the gateway: without
OPENAI_API_KEY on the API server they are held (`llm_unavailable`) and store nothing; the
screen then says so and claims no coverage.
"""

from __future__ import annotations

import streamlit as st
from workbench import client, messages, widgets

st.title("Coverage checklist 補償チェックリスト")
st.caption(
    "Each condition is met, not_met or unclear, with the clause it rests on. Without a "
    "policy clause and a document behind it, the answer is unclear, never 'covered'."
)
claim_id = widgets.claim_picker("coverage_screen_claim")
if claim_id is None:
    st.stop()

col_a, col_b = st.columns(2)
if col_a.button("Run extraction", key="run_extraction"):
    run = client.post(f"/claims/{claim_id}/extraction")
    if messages.show(run, "Extraction"):
        st.success(f"Extraction completed: {len(run.body['facts'])} fact(s).")
if col_b.button("Run coverage check", key="run_coverage"):
    run = client.post(f"/claims/{claim_id}/coverage")
    if messages.show(run, "Coverage check"):
        st.success("Coverage check completed.")

st.subheader("Extracted facts")
facts = client.get(f"/claims/{claim_id}/facts")
if messages.show(facts, "Facts"):
    if not facts.body:
        st.info("No facts extracted yet (run extraction; it needs the model).")
    else:
        widgets.table(
            [
                {
                    "field": f["field"],
                    "value": f["value"],
                    "confidence": f["confidence"],
                    "needs review": f["needs_review"],
                    "review": f["review_status"],
                    "source": f"{f['document_id']} p.{f['page']}",
                }
                for f in facts.body
            ]
        )

st.subheader("Coverage")
latest = client.get(f"/claims/{claim_id}/coverage")
if latest.detail == "coverage_not_found":
    st.info(
        "No completed coverage check yet. Coverage is not assumed: run the check (it needs "
        "the model) or treat every condition as unclear."
    )
elif messages.show(latest, "Coverage"):
    body = latest.body
    wording = body.get("wording") or {}
    st.markdown(
        f"Assessment `{body.get('assessment_id')}` against wording "
        f"**{wording.get('product_code', '—')} {wording.get('version', '')}**"
    )
    widgets.table(
        [
            {
                "condition": r["condition"],
                "result": r["result"],
                "clause": f"{r['policy_citation']['clause_code']} "
                f"(v{r['policy_citation']['wording_version']}, "
                f"pp.{r['policy_citation']['page_start']}-{r['policy_citation']['page_end']})",
                "evidence": (
                    f"{r['evidence']['document_id']} p.{r['evidence']['page']}"
                    if r.get("evidence")
                    else "—"
                ),
                "missing documents": ", ".join(r["missing_documents"]) or "—",
                "rationale": r.get("rationale") or "—",
            }
            for r in body["results"]
        ]
    )
    missing = sorted({d for r in body["results"] for d in r["missing_documents"]})
    if missing:
        st.warning("Documents still missing: " + ", ".join(missing))

with st.expander("Search this claim's documents"):
    query = st.text_input("Query", key="search_query")
    if st.button("Search", key="search") and query.strip():
        found = client.post(f"/claims/{claim_id}/search", {"query": query})
        if messages.show(found, "Search"):
            widgets.table(found.body["results"], ["document_id", "page", "text"])
