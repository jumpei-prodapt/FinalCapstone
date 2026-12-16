"""Stand-in models for the offline run: no key, no network, the same answer every time.

`StandInModel` sits where the OpenAI transport would (app.state.llm_transport) and answers
two purposes:

- `copilot`: first a document_search (and a policy_lookup when the question names a
  clause), then an answer built from the best-matching line of what the tools returned,
  cited; when no line shares a keyword with the question, it abstains without a citation.
- `judge`: a lexical judge. A statement is supported when its numbers and placeholders all
  appear in one cited source and it shares a keyword with it; the answer abstains when it
  says the information is not there; relevancy follows keyword overlap with the question.

It proves the plumbing (gateway, prompts, parsing, metrics, files) and gives a baseline
that the real judge must beat on the calibration set. Its scores say nothing about the
copilot's real quality.
"""

from __future__ import annotations

import json
import re
from typing import Any

_BLOCK = re.compile(r'<third_party_data source="([^"]*)"[^>]*>\n(.*?)\n</third_party_data>', re.S)
_WORD = re.compile(r"[a-z]{4,}")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_TOKEN = re.compile(r"tok_[a-z_]+_[A-Za-z0-9]+")
_ABSTAIN = re.compile(
    r"\b(do(?:es)? not (?:include|hold|contain|show|tell|say|have)|cannot tell|can't tell|"
    r"no (?:police|surveyor|such)\b|not (?:in|among) the (?:claim'?s? )?documents|"
    r"unable to (?:find|tell))",
    re.I,
)
_STOP = frozenset(
    "what which does that this with from have their there about according claim claims "
    "state states said says much many when where whose amount says report".split()
)


def keywords(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP}


def blocks(messages: list[dict[str, str]]) -> list[tuple[str, str]]:
    """(source, text) of every data block in the user messages."""
    found: list[tuple[str, str]] = []
    for message in messages:
        if message["role"] == "user":
            found += _BLOCK.findall(message["content"])
    return found


class StandInModel:
    """The transport interface the gateway calls (app.llm.gateway.Transport)."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str:
        self.calls.append({"purpose": purpose, "model": model, "messages": messages})
        if purpose == "copilot":
            return json.dumps(self._copilot(messages))
        if purpose == "judge":
            return json.dumps(self._judge(messages))
        return json.dumps({"facts": [], "conditions": []})

    # -- the copilot --

    def _copilot(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        question = messages[1]["content"].split("\n", 1)[-1]
        if len(messages) == 2:
            calls: list[dict[str, Any]] = [
                {"tool": "document_search", "args": {"query": question[:200]}}
            ]
            if "clause" in question.lower():
                calls.append({"tool": "policy_lookup", "args": {}})
            return {"tool_calls": calls}
        wanted = keywords(question)
        best: tuple[int, str, dict[str, Any]] | None = None
        for _source, text in blocks(messages[2:]):
            body = _json(text)
            result = body.get("result") or {}
            for hit in result.get("results", []):
                for line in str(hit.get("text", "")).splitlines():
                    score = len(wanted & keywords(line))
                    if score and (best is None or score > best[0]):
                        cite = {"document_id": hit["document_id"], "page": hit["page"]}
                        best = (score, line.strip(), cite)
            for clause in result.get("clauses", []):
                text_ = f"{clause.get('title', '')} {clause.get('text', '')}"
                score = len(wanted & keywords(text_)) + 1  # a named clause wins ties
                if score > 1 and (best is None or score > best[0]):
                    first = str(clause.get("text", "")).split(". ")[0].strip()
                    best = (
                        score,
                        f"Clause {clause['clause_code']}: {first}",
                        {"clause_code": clause["clause_code"]},
                    )
        if best is None:
            return {
                "answer": "The claim's documents do not include that, so I cannot tell.",
                "citations": [],
            }
        return {
            "answer": f"According to the source, {best[1].rstrip('.')}.",
            "citations": [best[2]],
        }

    # -- the judge --

    def _judge(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        found = dict(blocks(messages))
        answer = found.get("answer", "")
        if "question" in found:
            question = found["question"]
            abstained = bool(_ABSTAIN.search(answer))
            wanted = keywords(question)
            share = len(wanted & keywords(answer)) / max(1, len(wanted))
            relevancy = 5 if share >= 0.5 else 4 if share >= 0.25 else 3 if share > 0 else 1
            if abstained:
                relevancy = 4 if share > 0 else 2
            return {"steps_done": [1, 2, 3], "abstained": abstained, "relevancy": relevancy}
        sources = {s.split(" ")[0]: t for s, t in found.items() if s.startswith("S")}
        statements: list[dict[str, Any]] = []
        supporting: set[str] = set()
        for sentence in re.split(r"(?<=[.!?])\s+", answer.strip()):
            if not sentence or _ABSTAIN.search(sentence):
                continue
            hits = [label for label, text in sources.items() if _supports(text, sentence)]
            statements.append({"supported": bool(hits), "sources": hits})
            supporting.update(hits)
        return {
            "statements": statements,
            "sources": [
                {"label": label, "supports_answer": label in supporting} for label in sources
            ],
        }


def _supports(source: str, sentence: str) -> bool:
    numbers = {n.replace(",", "") for n in _NUMBER.findall(sentence)}
    plain = source.replace(",", "")
    if any(n not in plain for n in numbers):
        return False
    if any(t not in source for t in _TOKEN.findall(sentence)):
        return False
    return bool(keywords(sentence) & keywords(source))


def _json(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}
