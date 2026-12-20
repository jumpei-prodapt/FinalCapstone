"""A call transcript whose speech-to-text left numbers as words (ADR-182, W322).

The claim's phone, plate, account and IFSC (canaries, declared on the form) are said digit
by digit and letter by letter; a new account is said too. Through the API: the stored text
holds the declared tokens and no spoken form, and neither does anything sent to the model
or the embedder. A transcript with an identifier said in a way no rule places is not stored
(fail closed, the warning `text_withheld`)."""

from __future__ import annotations

import re

from app.privacy.spoken import spoken_view
from tests.support import documents
from tests.support.api import Api
from tests.support.forms import canary
from tests.support.llm import FakeEmbedder, FakeLLM

WORDS = "zero one two three four five six seven eight nine".split()


def said(value: str) -> str:
    return " ".join(WORDS[int(c)] if c.isdigit() else c.lower() for c in value if c.isalnum())


def _compact(text: str) -> str:
    return re.sub(r"[^0-9a-z]", "", text.casefold())


PHONE = re.sub(r"\D", "", canary("personal.phone"))[-10:]
SPOKEN = {
    "personal.phone": said(PHONE),
    "vehicle.plate": said(canary("vehicle.plate")),
    "financial.account": said(canary("financial.account")),
    "financial.ifsc": said(canary("financial.ifsc")),
    "financial.account (new)": said(canary("financial.account", 1)),
}
CALL = "\n".join(
    [
        "[00:00:04] spk_0: thank you for calling the claims helpline",
        f"[00:00:09] spk_1: my mobile is {SPOKEN['personal.phone']}",
        f"[00:00:15] spk_1: the car number is {SPOKEN['vehicle.plate']}",
        f"[00:00:21] spk_1: my account is {SPOKEN['financial.account']}",
        f"[00:00:27] spk_1: ifsc {SPOKEN['financial.ifsc']}",
        f"[00:00:33] spk_1: please also note {SPOKEN['financial.account (new)']}",
        "[00:00:40] spk_0: thank you a surveyor will call you in one or two days",
    ]
)


def _clear_forms(text: str) -> list[str]:
    compact = _compact(text)
    return [name for name, form in SPOKEN.items() if _compact(form) in compact]


def test_values_said_as_words_are_tokenised_in_stored_text_prompts_and_embeddings(
    api: Api, fake_llm: FakeLLM, fake_embedder: FakeEmbedder
) -> None:
    claim_id = api.submitted_claim_id()
    upload = api.uploaded(
        "transcript", "call.txt", documents.transcript(CALL), "text/plain", claim_id
    )

    stored = api.document(upload["document_id"])["text"]
    assert stored is not None, "the transcript is kept"
    assert _clear_forms(stored) == []
    assert spoken_view(stored).runs == []
    assert "tok_phone_" in stored and "tok_plate_" in stored and "tok_acct_" in stored
    assert "one or two days" in stored, "ordinary words stay"

    assert api.extract(claim_id).status_code == 200
    prompts = "\n".join(call.content() for call in fake_llm.calls)
    assert prompts, "the transcript reached the extraction prompt"
    assert _clear_forms(prompts) == []
    assert _clear_forms("\n".join(fake_embedder.texts())) == []


def test_a_transcript_with_an_identifier_no_rule_places_is_withheld(api: Api) -> None:
    """Eight digits said one by one that match no declared value and no recogniser: held."""
    claim_id = api.submitted_claim_id()
    text = "[00:00:09] spk_1: the reference is " + said("37104928") + " okay"

    upload = api.uploaded(
        "transcript", "call.txt", documents.transcript(text), "text/plain", claim_id
    )

    assert upload["warnings"] == [{"code": "text_withheld", "claim_id": None}], upload
    assert api.document(upload["document_id"])["text"] is None
