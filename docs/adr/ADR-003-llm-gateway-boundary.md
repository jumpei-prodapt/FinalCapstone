---
id: ADR-003
title: One LLM gateway checks every prompt, response and embedding input and holds on any doubt; tests swap only the transport behind it
importance: high
criteria: [red_line_control, spec_change]
decided_by: human
status: accepted
approved_in: Owner in chat in the spec-llm-coverage session on 2026-12-12 (transport swapped behind the checks; hold on detection; both as recommended)
date: 2026-12-12
sources:
  - PLAN.md 2.1 (one exit to the LLM, prompts and responses checked, fail-closed, embeddings checked even though local), 2.2, 2.3 (a stage that did not run is not "no problem"), 2.4 (the LLM only proposes)
  - AGENTS.md red line 1 ("Text reaches an LLM only through app/llm/gateway.py, tokenised")
  - docs/adr/ADR-010-llm-gpt-6-luna.md (gpt-6-luna for every stage; the real API costs money and is for evaluation)
  - docs/adr/ADR-007-copilot-proposes-only.md
  - tests/architecture/test_boundaries.py and harness/arch.py (no LLM SDK import outside app/llm/gateway.py)
  - tests/leakage/test_undeclared_free_text.py::test_the_app_holds_no_canary_value (only app/llm/ may read the canaries, as a tripwire)
  - "command: grep -rn OPENAI_API_KEY .github/workflows/ci.yml (only the ai-quality job has the key)"
revisit_when: A second LLM provider or a hosted embedding API is added, the copilot gets tools that change state, or held runs from false positives exceed what people can clear
---

## Context

Red line 1 needs one place where text leaves for a model, and that place must refuse rather
than guess. The M1 acceptance tests for LEAK-LLM-PROMPT, LEAK-LLM-RESPONSE, LEAK-VECTOR and
NEG-PROMPT-INJECTION are written before the gateway exists, so how the tests see what
crosses the boundary, and how CI avoids the real OpenAI API, has to be fixed now. The
endpoints the tests drive are in ADR-034; where vectors live and the local embedding model
are in ADR-004.

## Options

How the tests replace the model (the main choice):

1. **A transport object on `app.state`, swapped by the tests (recommended).** The gateway
   does every check and then hands the checked request to `app.state.llm_transport`; the
   tests put a recording fake there. What the fake records is exactly what OpenAI would
   have received. Costs: the transport interface below becomes part of the spec.
2. A `llm_provider = "fake"` setting with a fake shipped in `app/`. No test seam to agree,
   but the tests cannot script a hostile or broken model (canary in a response, obeying an
   injected instruction), and test code ships in the product.
3. Mock OpenAI at the HTTP level (a local server or `respx`). Exercises the real SDK path,
   but ties every test to OpenAI's wire format and adds the SDK to the test loop.
4. FastAPI `dependency_overrides`. Simple, but misses work that runs outside a request
   (the job worker of PLAN.md 2.6).

What the gateway does with a clear value it finds: **hold** (recommended: a clear value in
a prompt means tokenisation missed something; in a response the model can only have it by
a leak or invention; either way a person looks) or tokenise it and carry on (fewer held
runs, but the run continues on data that has already shown a defect).

## Decision

Option 1, and hold. In detail:

- **One module.** Every LLM completion and every embedding goes through
  `app/llm/gateway.py`. Embeddings are local (ADR-004) but are checked the same way,
  because their inputs, search queries and stored chunks are sinks (PLAN.md 2.1).
- **Checks.** Before sending, every message text, and every text to embed, is scanned with
  the privacy recognisers (`app/privacy`) and the canary tripwire. After receiving, the
  response is scanned the same way. Tokens (`tok_<class>_<body>`) are allowed.
- **Fail-closed.** Any of these stops the call and raises `app.llm.gateway.LLMHeld` with a
  `reason` code, and the stage is held: nothing from it is stored or returned, nothing is
  made up (no default `met`), and the claim is not treated as checked (PLAN.md 2.3).
  Codes: `llm_prompt_blocked`, `llm_response_blocked`, `vector_input_blocked`,
  `llm_unavailable` (transport error or timeout, or no API key configured),
  `llm_output_invalid` (not the JSON the stage asked for). The exception, logs and audit
  carry the code only, never the text.
- **Seam.** The gateway reads `app.state.llm_transport` and `app.state.embedder` on every
  call, so whatever is there at the time of the call is used:
  - `llm_transport.complete(*, purpose: str, model: str, messages: list[dict[str, str]],
    response_format: dict | None) -> str`, where `messages` are `{"role", "content"}` and
    the result is the model's raw text (JSON for structured stages). `purpose` names the
    stage: `extraction`, `coverage` in M1; later `damage`, `summary`, `copilot`.
  - `embedder.embed(texts: list[str]) -> list[list[float]]`, 384 numbers per text (ADR-004).
  - `app.state.llm_gateway` has `complete(*, purpose, messages, response_format=None) -> str`
    and `embed(texts) -> list[list[float]]`, both raising `LLMHeld`. The leak tests call
    these two directly to prove the gateway's own checks; everything else is tested
    through the API.
  - `create_app` builds the defaults lazily: the OpenAI transport only when an API key is
    configured, otherwise a transport that raises (`llm_unavailable`); the local embedding
    model only on first use. A test that replaces them never loads a model or opens a
    connection.
- **Tests and CI never call OpenAI.** `tests/conftest.py` installs a recording fake
  transport and a deterministic fake embedder for every test and removes `OPENAI_API_KEY`
  from the environment. The real API is used only by the evaluation (`make gate-ai`, whose
  CI job has the key) and the load test, with synthetic, tokenised data (ADR-010).
- **Untrusted text stays data.** Document text goes into the user message inside a
  delimited block that says it is data from a third party; it never goes into the system
  message. Model output is parsed into the stage's schema; a field the schema does not have
  (an "approve payment" action, say) is ignored, and nothing the model says can call a
  payment, approval or payee function (ADR-007).

## Consequences

- The leak tests can prove a negative: they scan what the fake transport and embedder
  received, and show with positive controls that the real document text reached them.
- Hostile model behaviour is testable without a model: the fake can echo a canary, obey an
  injected instruction or fail.
- The transport interface is spec. Changing it is a spec change of the tests in
  `tests/support/llm.py`.
- Recogniser false positives (a 10-digit invoice number read as a phone number) hold runs.
  Their rate is unmeasured; measure it on the generated documents and record it in
  docs/weaknesses.md.
- Not decided here: the prompt texts, retries and timeouts, the per-stage JSON schemas
  beyond what ADR-034 fixes, and token metering. These are implementation choices.
- Extended by ADR-046 (owner, 2026-12-13): the gateway and the transport take an optional
  `images` argument, redacted JPEG photos for the `damage` stage only; text-only calls are
  unchanged.
