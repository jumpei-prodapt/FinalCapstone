"""Chat (チャット) with the copilot, and page-cited document summaries. Q4 and Q6.

The copilot is one agent behind the gateway with read tools and one proposing tool; it
can propose a payout but never approve, execute, change a payee or open a case. Its
answer cites documents (with pages) and clauses. A medical report's summary is the
injury handler's alone; anyone else is refused by the API and the refusal is audited.
Both need OPENAI_API_KEY on the API server; without it they are held.
"""

from __future__ import annotations

import streamlit as st
from workbench import client, messages, widgets

st.title("Chat チャット")
claim_id = widgets.claim_picker("chat_screen_claim")
if claim_id is None:
    st.stop()

tab_chat, tab_summary = st.tabs(["Ask the copilot", "Document summary"])

with tab_chat:
    st.caption(
        "Answers cite their sources. The copilot can only propose; a person approves. "
        "Your question is tokenised by the API before any model sees it; answers show tokens."
    )
    # Per user and claim: switching identity never shows another user's answers.
    history_key = f"chat:{st.session_state.get('username')}:{claim_id}"
    for turn in st.session_state.get(history_key, []):
        with st.chat_message(turn["role"]):
            widgets.plain(turn["text"])
    question = st.chat_input("Ask about this claim")
    if question:
        with st.chat_message("user"):
            widgets.plain(question)
        reply = client.post(f"/claims/{claim_id}/copilot", {"question": question})
        with st.chat_message("assistant"):
            if messages.show(reply, "Copilot"):
                body = reply.body
                widgets.plain(body.get("answer") or "(no answer)")
                if body.get("citations"):
                    st.markdown("**Citations**")
                    widgets.table(body["citations"])
                if body.get("tool_calls"):
                    st.caption(
                        "Tools: "
                        + ", ".join(f"{t['tool']} ({t['outcome']})" for t in body["tool_calls"])
                    )
                if body.get("dropped_citations"):
                    st.caption(
                        f"{body['dropped_citations']} citation(s) could not be verified and "
                        "are not shown."
                    )
                for proposal in body.get("proposals", []):
                    approver = proposal.get("required_approver_role") or "unknown"
                    st.info(
                        f"Proposed payout {proposal['payment_id']} · waiting for approval by "
                        f"{approver} · not approved · not paid. It waits in the approval "
                        "queue; nothing was executed."
                    )
                answer = body.get("answer") or ""
            else:
                held = reply.body.get("reason") if isinstance(reply.body, dict) else None
                answer = f"(refused or held: {reply.detail or held or reply.status})"
        st.session_state.setdefault(history_key, []).extend(
            [{"role": "user", "text": question}, {"role": "assistant", "text": answer}]
        )

with tab_summary:
    st.caption("Summaries cite pages. Pages that could not be read are listed, never filled in.")
    docs = client.get(f"/claims/{claim_id}/documents")
    if messages.show(docs, "Documents"):
        options = {
            f"{d['kind']} · {d['page_count']} p · {d['document_id'][:8]}": d["document_id"]
            for d in docs.body
        }
        if options:
            label = st.selectbox("Document", list(options), key="summary_doc")
            if st.button("Summarise", key="summarise"):
                run = client.post(f"/documents/{options[label]}/summary")
                completed = messages.show(run, "Summary")
                body = run.body if isinstance(run.body, dict) else {}
                if "page_count" in body:
                    st.markdown(
                        f"{body['page_count']} pages · read {len(body['read_pages'])} · "
                        f"**not readable: {', '.join(map(str, body['unread_pages'])) or 'none'}**"
                    )
                if completed:
                    for point in body["points"]:
                        pages = ", ".join(f"p.{n}" for n in point["pages"])
                        widgets.plain(f"- {point['text']} ({pages})")
                    if body.get("dropped_points"):
                        st.caption(
                            f"{body['dropped_points']} point(s) dropped: they cited no page "
                            "that was read."
                        )
        else:
            st.caption("No documents visible to this user.")
