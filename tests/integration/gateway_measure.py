"""Measure how often the gateway's check holds a legitimate prompt (ADR-003, W30).
Run: uv run python -m tests.integration.gateway_measure

A legitimate prompt holds tokens and ordinary words only. Every text below is one the
pipeline will send, built from the generated fixtures (tests/fixtures/synthetic) and the
leak tests' documents, tokenised by the real pipeline without the vault
(tokenise_for_measurement_only), then checked exactly as the gateway checks it
(app/privacy/scan.clear_value_findings and the tripwire). A text counts as held when the
check finds anything; the report prints the kinds found, never the text.

- clauses: each policy wording clause (title and text), as the coverage prompt carries it;
- documents: each fixture free text and PDF text layer after tokenisation (texts the
  pipeline refuses are counted apart: they never reach a prompt);
- prompts: whole messages from app.llm.prompts.build_messages, one extraction prompt per
  document and one coverage prompt per claim (all its documents and the wording);
- name check (W24 proposal, `--name-check`): the same texts through the extra name check,
  and its recall on the hard name rows of the recogniser measurement.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path

from cryptography.fernet import Fernet

from app.llm.prompts import ThirdPartyText, build_messages
from app.llm.tripwire import Tripwire
from app.privacy.free_text import RecognitionFailed, tokenise_for_measurement_only
from app.privacy.scan import clear_value_findings
from app.privacy.tokens import Tokenizer
from tests.support import documents, free_text

ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC = ROOT / "tests" / "fixtures" / "synthetic"
_TOKENIZER = Tokenizer("g" * 32, Fernet.generate_key().decode())
_TRIPWIRE = Tripwire.from_file(ROOT / "eval" / "canaries.json")

INSTRUCTIONS = (
    "You extract facts from motor insurance claim documents for an adjuster. Report each "
    "fact with the field name, the value as written, your confidence from 0 to 1 and the "
    "page it is on. Answer in JSON."
)
TASK = "Extract the facts from the pages below."
COVERAGE_TASK = (
    "For each condition below, judge met, not_met or unclear from the claim's documents and "
    "point to the page that evidences it. The policy wording follows."
)

Check = Callable[[str], list[str]]


def gateway_check(text: str) -> list[str]:
    """What the gateway's check finds before the name list: recognisers, shapes, tripwire.
    The name list (ADR-040) is measured on its own with --name-check."""
    return sorted(set(clear_value_findings(text)) | set(_TRIPWIRE.classes_in(text)))


def clauses() -> Iterator[tuple[str, str]]:
    for path in sorted((SYNTHETIC / "policy").glob("*.json")):
        for clause in json.loads(path.read_text(encoding="utf-8"))["clauses"]:
            yield f"clause {clause['clause_code']}", f"{clause['title']}. {clause['text']}"


def _pdf_text(raw: bytes) -> str:
    from io import BytesIO

    from pypdf import PdfReader

    return "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(raw)).pages)


def raw_documents() -> Iterator[tuple[str, str, str]]:
    """(claim, where, clear text) for every free text the fixtures hold."""
    for claim in sorted(p for p in (SYNTHETIC / "claims").iterdir() if p.is_dir()):
        form = json.loads((claim / "form.json").read_text(encoding="utf-8"))
        for key in ("description", "location"):
            if form.get(key):
                yield claim.name, f"{claim.name}/form.{key}", form[key]
        if (claim / "email.eml").exists():
            text = documents.email_text((claim / "email.eml").read_bytes())
            yield claim.name, f"{claim.name}/email", text
        if (claim / "transcript.txt").exists():
            yield claim.name, f"{claim.name}/transcript", (claim / "transcript.txt").read_text()
        if (claim / "scan.pdf").exists():
            text = _pdf_text((claim / "scan.pdf").read_bytes())
            if text.strip():
                yield claim.name, f"{claim.name}/scan.pdf", text
        estimate = json.loads((claim / "estimate.json").read_text(encoding="utf-8"))
        lines = [str(estimate.get("garage_name", ""))] + [
            f"{item['item']}: INR {item.get('amount', '')}" for item in estimate["items"]
        ]
        yield claim.name, f"{claim.name}/estimate", "\n".join(lines)
    yield "leak-tests", "every-canary letter", free_text.every_canary_letter()
    yield "leak-tests", "cl_30418 email", documents.email_text(free_text.cl_30418_email())
    yield "leak-tests", "cl_30418 transcript", free_text.cl_30418_transcript().decode()
    injection = documents.email_text(free_text.cl_30418_injection_email())
    yield "leak-tests", "injection email", injection


def tokenised_documents() -> tuple[list[tuple[str, str, str]], list[str]]:
    kept, refused = [], []
    for claim, where, text in raw_documents():
        try:
            kept.append((claim, where, tokenise_for_measurement_only(_TOKENIZER, text).text))
        except RecognitionFailed as failure:
            refused.append(f"{where} ({failure.reason})")
    return kept, refused


def prompts(docs: list[tuple[str, str, str]]) -> Iterator[tuple[str, str]]:
    wording = "\n".join(text for _, text in clauses())
    by_claim: dict[str, list[ThirdPartyText]] = {}
    for claim, where, text in docs:
        item = ThirdPartyText(source=f"document {where} page 1", text=text)
        by_claim.setdefault(claim, []).append(item)
        messages = build_messages(instructions=INSTRUCTIONS, task=TASK, data=[item])
        yield f"extraction {where}", "\n".join(m["content"] for m in messages)
    for claim, items in by_claim.items():
        messages = build_messages(
            instructions=INSTRUCTIONS, task=f"{COVERAGE_TASK}\n\n{wording}", data=items
        )
        yield f"coverage {claim}", "\n".join(m["content"] for m in messages)


def _out(line: str) -> None:
    sys.stdout.write(line + "\n")


def tally(label: str, texts: list[tuple[str, str]], check: Check) -> tuple[int, int]:
    held = [(where, check(text)) for where, text in texts]
    held = [(where, kinds) for where, kinds in held if kinds]
    kinds = Counter(kind for _, found in held for kind in found)
    _out(f"{label}: held {len(held)} of {len(texts)}  kinds={dict(sorted(kinds.items()))}")
    for where, found in held:
        _out(f"    {where}: {', '.join(found)}")
    return len(held), len(texts)


def main(argv: list[str]) -> None:
    docs, refused = tokenised_documents()
    groups = {
        "clauses": list(clauses()),
        "documents": [(where, text) for _, where, text in docs],
        "prompts": list(prompts(docs)),
    }
    _out(f"refused by tokenisation (never sent): {len(refused)} {refused}")
    _out("== control: the same documents before tokenisation ==")
    tally("raw documents", [(where, text) for _, where, text in raw_documents()], gateway_check)
    _out("== gateway check (recognisers, self-check shapes, tripwire) ==")
    for label, texts in groups.items():
        tally(label, texts, gateway_check)
    if "--name-check" in argv:
        from tests.integration.name_check_measure import report

        report(groups)


if __name__ == "__main__":
    main(sys.argv[1:])
