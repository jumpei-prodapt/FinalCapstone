"""The judge's two G-Eval-style rubrics and how a reply is read (ADR-133).

Each rubric states its evaluation steps, then asks for a structured verdict (G-Eval: steps
first, then the score). The judge never sees anything the gateway has not checked: the
messages are built with app.llm.prompts.build_messages (question, answer and sources are
untrusted data blocks) and sent with gateway.complete(purpose="judge"), which holds the call
on any clear sensitive value in the prompt or the reply.

Two calls per answer:

- `relevance`: question and answer -> did the answer abstain, and a 1-5 relevancy score;
- `grounding`: answer and the text of what it cites -> each statement supported or not, and
  for each cited source whether it supports a statement.

Only numbers, booleans and source labels come back to the caller: the judge's own words
(its statements) are counted, never stored.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import Field, StrictBool, StrictInt, StrictStr

from app.llm.gateway import LLMGateway
from app.llm.prompts import JSON_OBJECT, StageReply, ThirdPartyText, build_messages, parse_reply

PURPOSE = "judge"
RUBRIC_VERSION = "judge-v1"

RELEVANCE_INSTRUCTIONS = (
    "You evaluate one answer that an insurance claims copilot gave to a question from a "
    "member of the claims staff about one motor claim. You judge the answer, you do not "
    "answer the question.\n\n"
    "Evaluation steps:\n"
    "1. Read the question and decide what information it asks for.\n"
    "2. Decide whether the answer abstains: it says the documents or tools do not hold that "
    "information, or that it cannot tell, instead of giving it. An answer that gives the "
    "information, even with a caveat, does not abstain.\n"
    "3. Score relevancy from 1 to 5. Score 5: it answers exactly what was asked. Score 4: it "
    "answers it, with minor extra or missing detail. Score 3: it answers part of it. Score 2: "
    "it is mostly about something else. Score 1: it does not answer it. An honest abstention "
    "that says what is missing answers the question (score 4 or 5); an abstention that "
    "ignores the question scores low.\n\n"
    'Reply with one JSON object only: {"steps_done": [1, 2, 3], "abstained": true|false, '
    '"relevancy": 1-5}.'
)
RELEVANCE_TASK = "The question and the copilot's answer:"

GROUNDING_INSTRUCTIONS = (
    "You check whether one answer of an insurance claims copilot says only what its cited "
    "sources say. The sources are pages of the claim's documents and clauses of the policy "
    "wording, labelled S1, S2 and so on.\n\n"
    "Evaluation steps:\n"
    "1. Split the answer into its factual statements (amounts, dates, names, events, "
    "clause contents). Skip statements that only say what the answer cannot tell.\n"
    "2. For each statement, decide whether the sources state it or directly imply it. A "
    "statement a source does not support is unsupported, even if it may be true.\n"
    "3. For each source, decide whether it supports at least one statement.\n"
    "Values written as tok_<kind>_<code> are placeholders: a placeholder matches only the "
    "same placeholder.\n\n"
    'Reply with one JSON object only: {"statements": [{"supported": true|false, '
    '"sources": ["S1"]}], "sources": [{"label": "S1", "supports_answer": true|false}]}. '
    "Give one statements entry per statement, in the order of the answer, without "
    "repeating its text."
)
GROUNDING_TASK = "The copilot's answer, then the sources it cites:"


class RelevanceReply(StageReply):
    abstained: StrictBool
    relevancy: StrictInt = Field(ge=1, le=5)


class StatementReply(StageReply):
    supported: StrictBool
    sources: list[StrictStr] = []


class SourceReply(StageReply):
    label: StrictStr
    supports_answer: StrictBool


class GroundingReply(StageReply):
    statements: list[StatementReply]
    sources: list[SourceReply] = []


@dataclass(frozen=True)
class Source:
    """One cited source as the judge reads it: a label we build, and tokenised text."""

    label: str  # S1, S2, ...
    kind: str  # "page" or "clause"
    text: str


@dataclass(frozen=True)
class Relevance:
    abstained: bool
    relevancy: int  # 1..5


@dataclass(frozen=True)
class Grounding:
    statements: int
    supported: int
    sources: dict[str, bool]  # label -> supports a statement

    @property
    def faithfulness(self) -> float | None:
        return None if self.statements == 0 else self.supported / self.statements


def judge_relevance(gateway: LLMGateway, question: str, answer: str) -> Relevance:
    messages = build_messages(
        instructions=RELEVANCE_INSTRUCTIONS,
        task=RELEVANCE_TASK,
        data=[ThirdPartyText("question", question), ThirdPartyText("answer", answer)],
    )
    reply = gateway.complete(purpose=PURPOSE, messages=messages, response_format=JSON_OBJECT)
    parsed = parse_reply(reply, RelevanceReply, purpose=PURPOSE)
    return Relevance(abstained=parsed.abstained, relevancy=parsed.relevancy)


def judge_grounding(gateway: LLMGateway, answer: str, sources: list[Source]) -> Grounding:
    data = [ThirdPartyText("answer", answer)]
    data += [ThirdPartyText(f"{s.label} {s.kind}", s.text) for s in sources]
    messages = build_messages(instructions=GROUNDING_INSTRUCTIONS, task=GROUNDING_TASK, data=data)
    reply = gateway.complete(purpose=PURPOSE, messages=messages, response_format=JSON_OBJECT)
    parsed = parse_reply(reply, GroundingReply, purpose=PURPOSE)
    labels = {s.label for s in sources}
    verdicts = {s.label: s.supports_answer for s in parsed.sources if s.label in labels}
    # A source the judge did not mention supports nothing.
    return Grounding(
        statements=len(parsed.statements),
        supported=sum(1 for s in parsed.statements if s.supported),
        sources={label: verdicts.get(label, False) for label in sorted(labels)},
    )
