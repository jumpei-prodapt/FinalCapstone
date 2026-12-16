"""The claim-scoped copilot panel (ADR-130): "Ask Copilot about this claim".

Pinned, it is the right column of the claim screen; unpinned, a right-side dialog. It
belongs to one claim and one user:

- History is kept in the browser session under `chat:{username}:{claim_id}` (the key the
  Chat page uses too). When the claim changes the panel closes; when the demo identity
  changes, every other user's `chat:*` entry is deleted, not hidden (one browser plays
  several users in the demo, ADR-097).
- The route stays stateless: each question reaches the model alone (W180). The panel
  says so.
- A citation opens through the API, which checks it again (this claim, this user, the
  page's OCR status, the wording in force). The screen never builds a link from model
  text; unreadable, restricted and unverifiable citations are shown as such.
- A proposal is shown as waiting for approval, not approved, not paid. The panel has no
  approve, execute, payee or investigation control: the copilot only proposes.
"""

from __future__ import annotations

from typing import Any

import streamlit as st

from workbench import client, messages, widgets
from workbench.identity import forget_other_users

OPEN = "copilot_open"
PINNED = "copilot_pinned"
CLAIM = "copilot_claim"
USER = "copilot_user"
QUESTION = "copilot_question"
SUGGESTED_QUESTIONS = (
    "What supports coverage?",
    "Summarize intake documents",
    "What is the payment status?",
)
CITED = "copilot_cited"  # the citation opened in the panel: {"claim_id", "citation"}

STATELESS_NOTE = (
    "Each question is answered on its own: earlier turns are shown here, not sent to the "
    "model. The copilot can only propose; a person approves. Your question is tokenised by "
    "the API before any model sees it; answers show tokens."
)
CHECKED_TOOLS_PROBLEM = ("forbidden", "refused", "unknown_tool", "invalid_args")


def history_key(claim_id: str) -> str:
    return f"chat:{st.session_state.get('username')}:{claim_id}"


def sync(claim_id: str) -> None:
    """Close the panel when the claim or the user changed since it was last drawn, and
    drop the previous user's history. Run on every draw of the claim screen."""
    username = st.session_state.get("username")
    if st.session_state.get(USER) != username:
        forget_other_users(username)
        st.session_state[OPEN] = False
        st.session_state.pop(QUESTION, None)
        st.session_state.pop(CITED, None)
        st.session_state[USER] = username
    if st.session_state.get(CLAIM) != claim_id:
        st.session_state[OPEN] = False
        st.session_state.pop(QUESTION, None)
        st.session_state.pop(CITED, None)
        st.session_state[CLAIM] = claim_id


def is_open() -> bool:
    return bool(st.session_state.get(OPEN))


def is_pinned() -> bool:
    return bool(st.session_state.get(PINNED, True))


def _open() -> None:
    st.session_state[OPEN] = True


def _close() -> None:
    st.session_state[OPEN] = False
    st.session_state.pop(CITED, None)


def _toggle_pin() -> None:
    st.session_state[PINNED] = not is_pinned()


def open_button() -> None:
    st.button(
        "Ask Copilot about this claim",
        key="copilot_open_button",
        type="primary",
        width="stretch",
        on_click=_open,
    )


def show(claim_id: str) -> None:
    """Draw the panel where the caller is (the pinned column), or as the dialog."""
    if is_pinned():
        _pinned(claim_id)
    else:
        _dialog(claim_id)


@st.fragment
def _pinned(claim_id: str) -> None:
    # A fragment: asking or opening a citation reruns the panel, not the claim screen.
    with st.container(border=True):
        _body(claim_id)


@st.dialog("Ask Copilot about this claim", width="large", position="right", on_dismiss=_close)
def _dialog(claim_id: str) -> None:
    _body(claim_id)


def _body(claim_id: str) -> None:
    st.subheader("Claim Copilot", anchor=False)
    st.caption(f"Review evidence for {claim_id}")
    st.caption("Copilot suggests. People approve.")
    left, right = st.columns(2)
    pin = left.button(
        "Unpin" if is_pinned() else "Pin",
        key="copilot_pin",
        help="Open as a dialog" if is_pinned() else "Show beside the claim",
    )
    close = right.button("Close Copilot", key="copilot_close")
    if pin or close:
        # The layout of the whole screen changes (column or dialog, or no panel), so the
        # app reruns, not only this fragment: a callback would redraw the panel alone.
        if pin:
            _toggle_pin()
        else:
            _close()
        st.rerun()

    key = history_key(claim_id)
    for index, turn in enumerate(st.session_state.get(key, [])):
        with st.chat_message(turn["role"]):
            reply = turn.get("reply")
            if reply is None:
                widgets.plain(turn["text"])
            else:
                _show_reply(claim_id, index, reply)

    cited = st.session_state.get(CITED)
    if cited and cited.get("claim_id") == claim_id:
        _show_cited(claim_id, cited["citation"])

    with st.expander("Suggested questions"):
        for index, prompt in enumerate(SUGGESTED_QUESTIONS):
            st.button(
                prompt,
                key=f"copilot_suggestion_{index}",
                width="stretch",
                on_click=_use_suggestion,
                args=(prompt,),
            )
    with st.form(f"copilot_form:{claim_id}", clear_on_submit=True):
        question = st.text_area("Your question about this claim", key=QUESTION)
        asked = st.form_submit_button("Ask", type="primary")
    with st.expander("About Copilot"):
        st.caption(STATELESS_NOTE)
    if asked and question.strip():
        _ask(claim_id, key, question.strip())


def _use_suggestion(prompt: str) -> None:
    # Prefill only; never call the model before the user chooses Ask.
    st.session_state[QUESTION] = prompt


def _ask(claim_id: str, key: str, question: str) -> None:
    reply = client.post(f"/claims/{claim_id}/copilot", {"question": question})
    stored = {"status": reply.status, "body": reply.body if isinstance(reply.body, dict) else {}}
    history = st.session_state.setdefault(key, [])
    history.append({"role": "user", "text": question})
    answer = stored["body"].get("answer") if reply.ok and not reply.held else None
    history.append({"role": "assistant", "text": answer or "", "reply": stored})
    st.rerun(scope="fragment")  # the pinned panel and the dialog are both fragments


def _show_reply(claim_id: str, index: int, stored: dict[str, Any]) -> None:
    reply = client.Reply(stored["status"], stored["body"])
    if not messages.show(reply, "Copilot"):
        _tool_calls(reply.body)
        _proposals(reply.body)  # a held run still reports the payout it stored
        return
    body = reply.body
    # Model text is shown literally (ADR-097): never Markdown or HTML.
    widgets.plain(body.get("answer") or "(no answer)")
    citations = body.get("citations") or []
    if citations:
        st.caption("Citations (each opens through the API, which checks it again):")
    for position, citation in enumerate(citations):
        label = _citation_label(citation)
        if label is None:
            continue
        st.button(
            label,
            key=f"copilot_cite:{claim_id}:{index}:{position}",
            on_click=_open_citation,
            args=(claim_id, citation),
        )
    dropped = body.get("dropped_citations") or 0
    if dropped:
        st.caption(
            f"{dropped} citation(s) could not be verified (not this claim's, a page that "
            "was not read, a restricted document, or not a clause in force) and are not shown."
        )
    _tool_calls(body)
    _proposals(body)


def _citation_label(citation: object) -> str | None:
    """A button label built from the API's checked ids, never from the answer text."""
    if not isinstance(citation, dict):
        return None
    if set(citation) == {"clause_code"} and isinstance(citation["clause_code"], str):
        return f"Open clause {citation['clause_code']}"
    if set(citation) == {"document_id", "page"} and isinstance(citation["document_id"], str):
        return f"Open document {citation['document_id'][:8]} · page {int(citation['page'])}"
    return None


def _open_citation(claim_id: str, citation: dict[str, Any]) -> None:
    st.session_state[CITED] = {"claim_id": claim_id, "citation": citation}


def _show_cited(claim_id: str, citation: dict[str, Any]) -> None:
    with st.container(border=True):
        if "clause_code" in citation:
            code = citation["clause_code"]
            st.markdown(f"**Clause {code}** (wording in force for {claim_id})")
            reply = client.get(f"/claims/{claim_id}/clauses/{code}")
            if _opened(reply, "Open clause"):
                body = reply.body
                st.caption(
                    f"{body['wording']} · {body['kind']} · pages "
                    f"{body['page_start']}–{body['page_end']}"
                )
                widgets.plain(body["title"])
                widgets.plain(body["text"])
            return
        document_id, page = citation["document_id"], int(citation["page"])
        st.markdown(f"**Document {document_id[:8]} · page {page}**")
        reply = client.get(f"/claims/{claim_id}/documents/{document_id}/pages/{page}")
        if _opened(reply, "Open page"):
            body = reply.body
            st.caption(
                f"{body['kind']} · page {body['page']} of {body['page_count']} · "
                f"OCR {body['ocr_status']}"
            )
            if body["state"] == "readable":
                widgets.plain(body["text"] or "(this page holds no text, for example a photo)")
            else:
                st.warning(
                    f"Not readable: page {body['page']} was not read by intake (OCR "
                    f"{body['ocr_status']}). There is no text, and none is filled in."
                )


def _opened(reply: client.Reply, action: str) -> bool:
    if reply.status == 404:
        st.warning(
            f"Could not be verified: **{reply.detail or 'not_found'}** (HTTP 404). "
            f"{messages.explain(reply.detail)}"
        )
        return False
    if reply.status == 403 and reply.detail == "medical_restricted":
        st.error(f"Restricted: **{reply.detail}** (HTTP 403). {messages.explain(reply.detail)}")
        return False
    return messages.show(reply, action)


def _tool_calls(body: dict[str, Any]) -> None:
    calls = body.get("tool_calls") or []
    if not calls:
        return
    shown = [
        f"{t['tool']} ({t['outcome']}{' ⚠' if t['outcome'] in CHECKED_TOOLS_PROBLEM else ''})"
        for t in calls
    ]
    st.caption("Tools: " + ", ".join(shown))


def _proposals(body: dict[str, Any]) -> None:
    for proposal in body.get("proposals") or []:
        role = proposal.get("required_approver_role") or "unknown (could not be read)"
        st.warning(
            f"Proposed payout {proposal['payment_id'][:8]} · waiting for approval by "
            f"**{role}** · **not approved** · **not paid**. A person decides in the Approval "
            "queue; nothing was executed.",
            icon="⏳",
        )
