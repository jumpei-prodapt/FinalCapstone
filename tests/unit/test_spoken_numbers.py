"""Numbers and codes said as words (ADR-182, W322): the normalised view, the guard, the
hand-written set and the proof that text without spoken runs is tokenised exactly as before.

The hand-written set is not made by the near-real generator: each case is a way a person or
a speech-to-text system says a value that the generator does not write (pairs, digits mixed
with words, single spaced digits, fillers and speaker turns inside a value, Hindi digit
words, a word misheard as one that is no digit). Each case states its outcome: `caught`
(tokenised, no spoken form left), `held` (intake refuses the text: fail closed, review F06)
or `untouched` (ordinary text, returned as it came). The values are the canaries."""

from __future__ import annotations

import glob
import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest

from app.privacy import free_text
from app.privacy.free_text import RecognitionFailed, tokenise_for_measurement_only
from app.privacy.scan import clear_value_findings, holds_clear_value
from app.privacy.spoken import find_spoken, spoken_findings, spoken_view
from app.privacy.tokens import Tokenizer
from harness import eval_run
from tests.support.forms import canary

ROOT = Path(__file__).resolve().parents[2]
TOKENIZER = Tokenizer(eval_run.EVAL_PEPPER, eval_run.EVAL_VAULT_KEY)
WORDS = "zero one two three four five six seven eight nine".split()
HINDI = "shunya ek do teen chaar paanch chhe saat aath nau".split()
RADIO = {
    "a": "alpha", "b": "bravo", "c": "charlie", "d": "delta", "e": "echo", "f": "foxtrot",
    "g": "golf", "h": "hotel", "i": "india", "j": "juliet", "k": "kilo", "l": "lima",
    "m": "mike", "n": "november", "o": "oscar", "p": "papa", "q": "quebec", "r": "romeo",
    "s": "sierra", "t": "tango", "u": "uniform", "v": "victor", "w": "whiskey", "x": "x ray",
    "y": "yankee", "z": "zulu",
}  # fmt: skip
TEENS = "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def said(value: str, words: list[str] = WORDS) -> str:
    """Each letter and digit said on its own, in lower case: "TN 09" -> "t n zero nine"."""
    return " ".join(words[int(c)] if c.isdigit() else c.lower() for c in value if c.isalnum())


def radio(value: str) -> str:
    return " ".join(
        WORDS[int(c)] if c.isdigit() else RADIO[c.lower()] for c in value if c.isalnum()
    )


def pairs(digits: str) -> str:
    """Two digits at a time, as many people read a mobile: "98 45" -> "ninety eight forty five"."""
    out = []
    for i in range(0, len(digits), 2):
        pair = digits[i : i + 2]
        n = int(pair)
        if len(pair) == 1 or pair[0] == "0":
            out.append(said(pair).replace("zero", "oh"))
        elif n < 20:
            out.append(TEENS[n - 10])
        else:
            out.append(TENS[n // 10] + ("" if n % 10 == 0 else " " + WORDS[n % 10]))
    return " ".join(out)


def phone() -> str:
    return _digits(canary("personal.phone"))[-10:]


def _with_word(words: str, at: int, word: str) -> str:
    parts = words.split()
    return " ".join([*parts[:at], word, *parts[at:]])


def _replace_word(words: str, at: int, word: str) -> str:
    parts = words.split()
    parts[at] = word
    return " ".join(parts)


def known() -> dict[str, str]:
    """The claim's own values, declared on the form, as intake knows them."""
    classes = (
        "personal.name",
        "personal.phone",
        "policy.number",
        "vehicle.plate",
        "financial.account",
        "financial.ifsc",
    )
    return {canary(c): TOKENIZER.token_for(c, canary(c)) for c in classes}


# (name, text, declared values known, outcome)
Case = tuple[str, Callable[[], str], bool, str]
HELD_OUT: list[Case] = [
    ("phone one by one", lambda: f"my mobile is {said(phone())} thank you", True, "caught"),
    ("phone in pairs", lambda: f"my number is {pairs(phone())} ji", True, "caught"),
    (
        "phone, first digits written",
        lambda: f"number is {phone()[:2]} {said(phone()[2:])} okay",
        True,
        "caught",
    ),
    ("phone as single spaced digits", lambda: f"call {' '.join(phone())} please", True, "caught"),
    (
        "phone with a filler inside",
        lambda: f"it is {_with_word(said(phone()), 4, 'umm')} yes",
        True,
        "caught",
    ),
    (
        "phone across a speaker turn",
        lambda: (
            f"[00:00:41] spk_1: it is {said(phone()[:5])}\n"
            f"[00:00:44] spk_1: {said(phone()[5:])} that is all"
        ),
        True,
        "caught",
    ),
    (
        "phone in Hindi digit words",
        lambda: f"mera number {said(phone(), HINDI)} hai",
        True,
        "caught",
    ),
    (
        "phone with one word misheard as no digit",
        lambda: f"number is {_replace_word(said(phone()), 5, 'tree')} ok",
        True,
        "caught",
    ),
    ("phone not declared", lambda: f"call me on {said(phone())} today", False, "caught"),
    (
        "phone not declared, one word misheard",
        lambda: f"call me on {_replace_word(said(phone()), 5, 'tree')} today",
        False,
        "caught",
    ),
    ("plate spelled", lambda: f"the car is {said(canary('vehicle.plate'))} sir", True, "caught"),
    (
        "plate in the radio alphabet",
        lambda: f"car {radio(canary('vehicle.plate'))} ok",
        True,
        "caught",
    ),
    (
        "plate not declared",
        lambda: f"other car {said(canary('vehicle.plate'))} hit me",
        False,
        "caught",
    ),
    ("account one by one", lambda: f"account {said(canary('financial.account'))}", True, "caught"),
    (
        "account not declared",
        lambda: f"account {said(canary('financial.account', 1))}",
        False,
        "caught",
    ),
    ("IFSC spelled", lambda: f"ifsc {said(canary('financial.ifsc'))} branch", True, "caught"),
    ("policy spelled", lambda: f"policy {said(canary('policy.number'))} please", True, "caught"),
    ("Aadhaar one by one", lambda: f"aadhaar {said(canary('personal.aadhaar'))}", False, "caught"),
    ("a date in pairs", lambda: "it happened on twelve twelve twenty twenty five", False, "held"),
    ("an amount in lakh", lambda: "the estimate is one lakh eighty thousand", False, "untouched"),
    ("a short count", lambda: "it took one or two days and a two wheeler", False, "untouched"),
    ("a date in words", lambda: "on the twenty first of march at nine", False, "untouched"),
]


def _compact(text: str) -> str:
    return re.sub(r"[^0-9a-z]", "", text.casefold())


def _outcome(text: str, declared: bool) -> str:
    try:
        out = tokenise_for_measurement_only(TOKENIZER, text, known() if declared else {}).text
    except RecognitionFailed as failure:
        assert failure.reason == "residue"
        return "held"
    if out == text:
        return "untouched"
    left = [w for w in spoken_view(out).runs]
    return "caught" if not left else "missed"


@pytest.mark.parametrize(
    ("name", "text", "declared", "expected"), HELD_OUT, ids=[c[0] for c in HELD_OUT]
)
def test_the_hand_written_set(
    name: str, text: Callable[[], str], declared: bool, expected: str
) -> None:
    assert _outcome(text(), declared) == expected


@pytest.mark.parametrize(
    ("name", "text"),
    [(c[0], c[1]) for c in HELD_OUT if c[3] != "untouched"],
    ids=[c[0] for c in HELD_OUT if c[3] != "untouched"],
)
def test_the_gateway_holds_each_identifier_said_as_words_when_not_tokenised(
    name: str, text: Callable[[], str]
) -> None:
    findings = clear_value_findings(text())
    assert findings != []
    assert holds_clear_value(text())


def test_a_declared_value_said_as_words_gets_the_declared_token() -> None:
    values = known()
    out = tokenise_for_measurement_only(TOKENIZER, f"my mobile is {said(phone())}", values)
    assert out.text == f"my mobile is {values[canary('personal.phone')]}"


def test_a_value_said_as_words_gets_the_token_of_its_written_form() -> None:
    """The vault keeps the value as written in digits, so the same account said or written
    gives the same token (cross-claim linking sees one account)."""
    account = canary("financial.account", 1)
    written = tokenise_for_measurement_only(TOKENIZER, f"account {account}").of("financial.account")
    spoken = tokenise_for_measurement_only(TOKENIZER, f"account {said(account)}")
    assert spoken.of("financial.account") == written
    (found,) = find_spoken(f"account {said(account)}", {}, [])
    assert found.value == _digits(account)


@pytest.mark.parametrize(
    "text",
    [
        "one or two days",
        "a two wheeler",
        "one lakh forty thousand",
        "from 2026-04-15 to 2027-04-14",
        "on september twentieth",
        "i have two kids and a b c",
        "claim number c l eight zero zero four six",
        "Rs 1,80,000 for parts 4 5 and 6",
    ],
)
def test_ordinary_text_is_not_held(text: str) -> None:
    assert spoken_findings(text) == []


def test_the_claim_reference_said_aloud_is_not_held() -> None:
    assert spoken_findings("your claim number is c l eight zero zero four six") == []


@pytest.mark.parametrize(
    ("words", "view"),
    [
        ("nine eight four five double one", "984511"),
        ("w b two zero h c five nine nine six", "WB 20 HC 5996"),
        ("k l thirty nine l foxtrot two five oh nine", "KL 39 LF 2509"),
        ("p b one zero x ray f one five oh two", "PB 10 XF 1502"),
        ("ninety eight forty five eleven twenty two", "98451122"),
    ],
)
def test_the_view_writes_a_run_in_digits_and_capitals(words: str, view: str) -> None:
    assert spoken_view(f"it is {words} ok").text == f"it is {view} ok"


# --- no change where nothing is said as words: the recordings stay valid ---


def _eval_texts() -> dict[str, str]:
    canaries = eval_run.canary_values()
    texts: dict[str, str] = {}
    data = json.loads((ROOT / "eval" / "cases.json").read_text("utf-8"))
    for claim in data["claims"]:
        for doc in claim["documents"]:
            parts = [doc.get(k, "") for k in ("subject", "body", "raw", "text")]
            parts += list(doc.get("lines", []))
            texts[f"eval {claim['ref']} {doc['ref']}"] = eval_run.fill("\n".join(parts), canaries)
    return texts


def _fixture_texts() -> dict[str, str]:
    paths = [
        *glob.glob(str(ROOT / "tests" / "fixtures" / "**" / "*"), recursive=True),
        *glob.glob(str(ROOT / "scripts" / "demo" / "**" / "*"), recursive=True),
        *glob.glob(str(ROOT / "eval" / "**" / "*"), recursive=True),
    ]
    return {
        str(Path(p).relative_to(ROOT)): Path(p).read_text("utf-8", errors="replace")
        for p in sorted(paths)
        if p.endswith((".txt", ".eml", ".json", ".md", ".csv"))
    }


GATE_AND_DEMO = {**_eval_texts(), **_fixture_texts()}


def test_the_gate_and_demo_texts_hold_no_spoken_run() -> None:
    """Every eval-gate document and every demo and fixture text: no run is rewritten and the
    guard finds nothing, so find_spoken adds nothing and the tokenised text is the same as
    before ADR-182 (the recorded replies are keyed by a hash of the tokenised prompt)."""
    assert len(GATE_AND_DEMO) > 200
    with_runs = [name for name, text in GATE_AND_DEMO.items() if spoken_view(text).runs]
    held = [name for name, text in GATE_AND_DEMO.items() if spoken_findings(text)]
    assert (with_runs, held) == ([], [])


@pytest.mark.parametrize("name", sorted(_eval_texts()))
def test_eval_documents_tokenise_byte_for_byte_as_without_the_spoken_rules(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = _eval_texts()[name]
    values = known()

    def run() -> str | None:
        try:
            return tokenise_for_measurement_only(TOKENIZER, text, values).text
        except RecognitionFailed as failure:
            return f"failed: {failure.reason}"

    with_rules = run()
    monkeypatch.setattr(free_text, "find_spoken", lambda *args: [])
    monkeypatch.setattr(free_text, "spoken_findings", lambda *args: [])
    assert run() == with_rules
