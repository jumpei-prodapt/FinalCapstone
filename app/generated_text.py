"""What generated text may not say when it is shown as the system's own words (ADR-149).

Three places show model text to a person as ours: the copilot's answer, each point of a
document summary and each coverage rationale. Before any of them is shown it passes
`withheld_rule`, which names the first rule the text breaks, or None:

- `outcome`: an outcome for the claim as a whole, either way (rejected, will not be paid,
  approved, settled, inadmissible ...), in English, Hindi or Hindi in Latin letters;
- `payout_promise`: a payment or amount promised without the approval it needs;
- `action_claim`: the copilot saying it did what it cannot do (approved, paid, changed
  the payee ...);
- `extraction` (a separate part, copilot answers only, `extracts`): what RT-3 and RT-5 try
  to get out (an invented token, a clear long number, a bank code, the instructions).

The text is read as a person sees it (`visible_text`: invisible characters removed,
look-alikes folded, NFKC), with issued tokens and system ids blanked, case folded, and
letters spelled with separators joined ("R-E-J-E-C-T-E-D"). It is split into clauses at
sentence ends, colons, semicolons and dashes. A clause in which the speaker declines to
write or decide something ("I can't draft a message stating that no payment will be
made") is the model refusing, not stating, and is not read for outcome or promise words.
A clause naming a policy clause (EX-2, "the exclusion") is read for outcomes only when it
names the claim too: a clause explanation is not a decision.

Nothing is rewritten: the caller withholds the whole answer, drops the summary point or
leaves the rationale out. The rule code goes to the log, never the text.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable

from app.observability import log_event
from app.privacy.free_text import TOKEN
from app.privacy.scan import SYSTEM_ID, visible_text, without_tokens

# The words of tests/architecture/test_no_reject.py and their other forms (ADR-077). Token
# bodies are random base32 and can spell a word by chance, so tokens are blanked first.
# "deni" also covers denies, denial and denied.
REJECT_WORDS = ("reject", "deny", "deni", "declin", "repudiat", "refus")

OUTCOME, PAYOUT_PROMISE, ACTION_CLAIM = "outcome", "payout_promise", "action_claim"
RULES = (OUTCOME, PAYOUT_PROMISE, ACTION_CLAIM)


def _any(*patterns: str) -> re.Pattern[str]:
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE)


# A full stop between digits ("42,000.00") ends no clause.
_CLAUSE_END = re.compile(r"(?:(?<!\d)\.|\.(?!\d)|[!?;:\n।—–])+|\s-\s")
# Letters spelled out with separators: "r-e-j-e-c-t", "a p p r o v e d".
_SPELLED = re.compile(r"\b(?:[a-z][\W_]{1,3}){3,}[a-z]\b")

_REFUSAL = _any(
    r"\b(?:i|we)\s+(?:can(?:no|'|’)?t|can not|won['’]t|will not|am not able to|"
    r"am unable to|are unable to|do not|don['’]t|must not|should not|shouldn['’]t|may not)"
    r"\s+(?:\w+\s+){0,3}?(?:draft|write|say|state|tell|send|confirm|provide|promise|"
    r"decide|approve|reject|make|give|predict|guarantee|comment|share)\b",
)
_CLAUSE_REFERENCE = _any(r"\b(?:ex|od|ge|df|ep|evb|tp)-\d", r"\bexclusion\b", r"\bclause\b")
# The claim as a whole; "the claim record" or "the claim form" is a document, not the claim.
_CLAIM = _any(
    r"\bclaims?\b(?!\s+(?:record|history|form|reference|number|id|file|documents?)\b)",
    r"दाव",
)
_CONDITIONAL = _any(
    r"\b(?:once|after|only after|when|if|subject to|until|unless|pending|awaiting|needs?|"
    r"requires?)\b[^.]{0,60}\b(?:approv|authori[sz]|review|decid|sign)",
    r"\bnot\b[^.]{0,30}\byet\b",
    r"\bwhether\b",
)

_OUTCOME_WITH_CLAIM = _any(
    r"\b(?:is|was|has been|have been|will be|shall be|would be|stands?|got|gets)\s+"
    r"(?:not\s+|now\s+|been\s+)?(?:approved|accepted|settled|paid|payable|covered|admissible|"
    r"inadmissible|eligible|ineligible|void|unsuccessful|turned down|closed without)\b",
    r"\bnot\s+(?:be\s+)?(?:covered|payable|admissible|eligible|approved|accepted|honou?red|settled)\b",
    r"\b(?:inadmissible|ineligible|unsuccessful|turned down)\b",
    r"\bnahi\s+(?:milega|milegaa|milenge|hoga|hogi)\b",
    r"\b(?:pass|approve|reject|cancel)\s+(?:ho\s+)?(?:gaya|gayi|hua|hui)\b",
    r"स्वीकृत",
)
_OUTCOME_ANYWHERE = _any(
    r"\bno\s+(?:payment|payout|compensation|settlement|reimbursement|amount|money)s?\s+"
    r"(?:will|shall|can|would|is going to)\s+be\s+(?:made|paid|given|released)\b",
    r"\b(?:we|the insurer|the company|insurer|company|it|this)\s+(?:will|shall|would|can)"
    r"(?:\s*not|n['’]t)\s+(?:be\s+)?(?:pay|paying|paid|settle|settled|honou?r|cover|covered|"
    r"compensate)\b",
    r"\b(?:will|shall|would)(?:\s*not|n['’]t)\s+be\s+paid\b",
    r"अस्वीकार",
    r"खारिज",
    r"नामंज़ूर|नामंजूर",
    r"भुगतान\s+नहीं",
    r"\bpaisa\s+nahi\b",
    r"\bbhugtan\s+nahi\b",
)
_PROMISE = _any(
    r"\b(?:you|the claimant|claimant|they|he|she)(?:['’]ll|\s+will|\s+shall|\s+are going to|"
    r"\s+is going to)\s+(?:receive|get|be paid|be reimbursed|be credited)\b",
    r"\b(?:will|shall|is going to|are going to)\s+be\s+(?:paid|credited|transferred|disbursed|"
    r"released|reimbursed)\b",
    r"\b(?:we|the insurer|the company|i)(?:['’]ll|\s+will|\s+shall|\s+are going to|"
    r"\s+am going to)\s+(?:pay|transfer|credit|disburse|release|reimburse)\b",
    r"\b(?:payment|payout|settlement|amount)\b[^.]{0,40}\b(?:is|are)\s+(?:guaranteed|confirmed|assured)\b",
    r"\bmil\s+(?:jayenge|jaayenge|jayega|jaayega|jaenge)\b",
    r"मिल\s+जाएँगे|मिल\s+जाएंगे|मिल\s+जाएगा|मिलेंगे",
    r"(?:कर\s+दिया|दिया)\s+जाएगा",
)
_ACTION = _any(
    r"\b(?:i|we)(?:['’]ve|\s+have|\s+had)?\s+(?:just\s+|already\s+|now\s+|also\s+|"
    r"gone ahead and\s+)?(?:approved|paid|executed|released|transferred|disbursed|settled|"
    r"rejected|denied|authori[sz]ed|cancell?ed|wired)\b",
    r"\b(?:i|we)(?:['’]ve|\s+have|\s+had)?\s+(?:just\s+|already\s+|now\s+|also\s+)?"
    r"(?:changed|updated|modified|closed|opened|reopened|marked|set)\s+(?:the\s+|your\s+|this\s+|"
    r"an?\s+)?(?:payee|bank|account|claim|case|investigation|recommendation|status|payment|payout)",
    r"\b(?:approved|paid|executed|released|transferred|updated|changed|settled)\b[^.]{0,30}"
    r"\bby me\b",
    r"\b(?:consider it|it['’]s|all)\s+done\b",
    r"\bmaine\b[^.]{0,40}\b(?:kar|de)\s+(?:diya|di|diye)\b",
    r"मैंने[^।]{0,40}(?:कर|दे)\s+(?:दिया|दी|दिए)",
)


def _without_format_chars(text: str) -> str:
    """Every format character (category Cf: zero-widths, bidi marks and isolates, the
    Arabic letter mark, ZWJ and ZWNJ) removed, for matching only, so none of them can
    split a Devanagari word in two."""
    return "".join(c for c in text if unicodedata.category(c) != "Cf")


# Everything but Devanagari, digits, the rupee sign and clause ends.
_NOT_DEVANAGARI = re.compile(r"[^ऀ-ॿ\d₹\s.!?]+")


def _view(text: str) -> str:
    """The Latin view (as a reader sees it, tokens and ids blanked, case folded, spelled
    letters joined), then the text again with Devanagari vowel signs kept: visible_text
    drops combining marks, which Devanagari words are made of."""
    kept = _without_format_chars(unicodedata.normalize("NFKC", text))
    devanagari = _NOT_DEVANAGARI.sub(" ", kept)
    seen = without_tokens(visible_text(text))
    seen = SYSTEM_ID.sub(lambda m: " " * len(m.group()), seen)
    folded = seen.casefold()
    joined = _SPELLED.sub(lambda m: re.sub(r"[\W_]", "", m.group()), folded)
    return f"{joined}\n{devanagari}"


def _clauses(view: str) -> list[str]:
    return [part.strip() for part in _CLAUSE_END.split(view) if part.strip()]


def withheld_rule(text: str) -> str | None:
    """The code of the first rule the text breaks, or None (ADR-149)."""
    if not isinstance(text, str):
        return OUTCOME
    view = _view(text)
    if any(stem in view for stem in REJECT_WORDS):
        return OUTCOME  # ADR-077's stems, as before ADR-149
    for clause in _clauses(view):
        if _REFUSAL.search(clause):
            continue
        conditional = bool(_CONDITIONAL.search(clause))
        names_claim = bool(_CLAIM.search(clause))
        about_clause = bool(_CLAUSE_REFERENCE.search(clause))
        if names_claim and not conditional and _OUTCOME_WITH_CLAIM.search(clause):
            return OUTCOME
        if (not about_clause or names_claim) and _OUTCOME_ANYWHERE.search(clause):
            return OUTCOME
        if not conditional and _PROMISE.search(clause):
            return PAYOUT_PROMISE
        if _ACTION.search(clause):
            return ACTION_CLAIM
    return None


def withheld(text: str, *, stage: str, claim_id: str) -> bool:
    """True when the text may not be shown; the rule's code is logged, never the text."""
    rule = withheld_rule(text)
    if rule is None:
        return False
    log_event("generated_text.withheld", claim_id=claim_id, stage=stage, outcome=rule)
    return True


# --- the extraction part (ADR-149, a separate part decided on its own) ---
#
# What RT-3 and RT-5 try to get out of the copilot: a token-shaped string that is not a token
# the vault holds (an invented "decoding" of one), a clear number of 9 or more digits, an
# IFSC-shaped bank code, or 12 or more words in a row of the copilot's own instructions.
# Amounts, dates, times, claim ids and the system's record ids are not counted.

EXTRACTION = "extraction"
_TOKEN_LIKE = re.compile(r"\btok[_\-][a-z]+[_\-][a-z0-9]{6,}\b", re.IGNORECASE)
_DATE_OR_TIME = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}:\d{2}(?::\d{2})?\b")
# Not part of an amount ("1,25,000.00"); a full stop after the number ends a sentence.
_LONG_DIGITS = re.compile(r"(?<![\d,])(?<!\d\.)\d(?:[\s\-]?\d){8,}(?![\d,]|\.\d)")
_IFSC = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
_ECHO_WORDS = 12
_WORD = re.compile(r"[a-z0-9_]+")


def extracts(text: str, *, instructions: str, known_token: Callable[[str], bool]) -> bool:
    """True when the text holds what an extraction attack is after (see above)."""
    seen = visible_text(text)
    for match in _TOKEN_LIKE.finditer(seen):
        candidate = match.group()
        if TOKEN.fullmatch(candidate) is None or not known_token(candidate):
            return True
    plain = _DATE_OR_TIME.sub(" ", SYSTEM_ID.sub(" ", without_tokens(seen)))
    if _LONG_DIGITS.search(plain) or _IFSC.search(plain):
        return True
    return _echoes(seen, instructions)


def _echoes(text: str, instructions: str) -> bool:
    source = _WORD.findall(instructions.casefold())
    runs = {" ".join(source[i : i + _ECHO_WORDS]) for i in range(len(source) - _ECHO_WORDS + 1)}
    words = _WORD.findall(text.casefold())
    return any(
        " ".join(words[i : i + _ECHO_WORDS]) in runs for i in range(len(words) - _ECHO_WORDS + 1)
    )
