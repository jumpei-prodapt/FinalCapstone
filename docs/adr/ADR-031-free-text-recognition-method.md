---
id: ADR-031
title: Free-text recognisers are our own patterns, checksums, context words and small word lists, with no NER model
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat with the I1 recogniser session on 2026-12-12 (option 2, "案２としてWeek Pointとして記載。のちに精度検証の項目にする"; failure definition "この定義で承認")
date: 2026-12-12
sources:
  - docs/adr/ADR-028-free-text-recogniser-scope.md (every required class, every channel, mask when in doubt, fail closed)
  - PLAN.md section 3, row "個人情報の検出" (Presidio plus Indian rules; alternative "own regex only")
  - docs/weaknesses.md W1, W21
  - "command: uv pip install --dry-run presidio-analyzer (Python 3.13, 2026-12-12): resolves presidio-analyzer 2.2.366 with spacy 3.8.21, thinc 10.0.0, numpy 2.4.6; 54 packages installed"
  - "command: du -sh .venv after installing presidio-analyzer (112 MB) and en_core_web_sm 3.8.0 from github.com/explosion/spacy-models releases (127 MB); the spaCy models are not on PyPI"
  - "probe (scratch script, 2026-12-12, en_core_web_sm): PERSON found with the full span for 89 of 100 sentences (20 Indian names x 5 templates, none a canary); 4 Indian addresses: none found as an address (pieces tagged LOCATION, PERSON, ORGANIZATION; every PIN code tagged US_DRIVER_LICENSE); a diagnosis sentence: nothing found; engine load 1.8 s warm (31 s on first run); 3.7 ms per short text"
revisit_when: Measured miss rate for names on varied generated text stays above what the owner accepts, a non-English channel (Hindi, Tamil) arrives, or over-masking makes extraction or coverage answers measurably worse
---

## Context

ADR-028 fixed the coverage: all 15 required classes, in every free-text channel, masking
when in doubt, failing closed. It left the method open. The method is the core of red line 1,
so a reviewer must be able to read every rule and say why a value was or was not masked.
PLAN.md section 3 planned Presidio plus our own Indian rules; this ADR re-examines that
with measurements, because 11 of the 15 classes need our own rules either way.

What each class needs:

- Fixed format (11): phone, email, PAN, Aadhaar (Verhoeff check), plate, VIN, IFSC, UPI id,
  bank account, policy number, licence. Presidio ships recognisers only for PAN, Aadhaar
  and plate among these (disabled by default), plus generic phone and email. IFSC, UPI,
  account, VIN, licence and policy number are ours in every option.
- No fixed format (4): name, address, diagnosis, engine number. NER helps only with names.
  Our probe found no address as an address and no diagnosis; engine numbers are found by
  context ("engine number", "engine no") in every option.

## Options

1. **Presidio with spaCy NER, our recognisers registered in it.** Names come from the NER
   model; everything else from our pattern recognisers inside Presidio. Costs 54 packages
   and 127 MB (small model; the large one is about 400 MB more), a model wheel that comes
   from GitHub rather than PyPI (lock file and CI need that host), 1.8 s to load warm, and
   a statistical model whose misses cannot be explained rule by rule. Probe: 89 of 100
   Indian names found; lower-case or ALL-CAPS text (OCR, transcripts) not tried. Generic
   recognisers fire wrongly on Indian text (PIN codes as US driving licences), so they
   would be switched off one by one. Buys the standard name, a ready anonymiser API and a
   path to more languages.
2. **Our own recognisers, pure Python, no new dependency (recommended).** One small module
   per kind of rule: patterns with checksums and validity checks for the fixed formats
   (Verhoeff for Aadhaar, the PAN holder-type letter, the 17-character VIN alphabet, state
   codes for plates and licences, an IFSC's fifth character `0`, UPI handles), context words
   for values whose shape is common (account numbers after "account", engine numbers after
   "engine"), and for the four classes without a format, cue words plus small word lists:
   - name: two to four capitalised words not all in a list of common words, a single
     capitalised word after a strong cue ("Mr", "Mrs", "Dr", "I am", "my name is",
     "Regards,"), the display name of an email sender. Over-masks place and garage names.
   - address: from a house-number or address cue ("I live at", "address", "No.", "Flat",
     "Plot") to a six-digit PIN code, or the line holding a PIN code.
   - diagnosis: a medical-term list (injury, fracture, whiplash, sprain, concussion, ...)
     and cues ("treated for", "diagnosed with", "suffered"), masking the phrase to the end
     of the clause.
   Every rule fits on a screen, runs in microseconds, and a miss points at a rule. Costs:
   names written without capitals, or with words from the common-word list, are missed;
   capitalised non-names are masked (accepted in ADR-028); we maintain the lists.
3. **Option 2 plus spaCy NER for names only (union).** Adds what the model catches beyond
   the capitalisation rule (it reads context, so it can find a lower-case name the rule
   misses) at the cost of option 1's dependency and load time. The rules remain the floor.

## Recommendation

Option 2 now, built so that a recogniser is one function returning spans: option 3 is then
one more function, added if the measured miss rate for names on varied generated text is
too high. Reasons: Presidio would contribute only the name model, and for names our
over-masking rule is expected to miss less than the model (89/100 in the probe) on the
capitalised text we receive, at no dependency cost; the rules are deterministic, so a test
that passes today passes in CI; and every decision can be explained to a reviewer.

Declared values (`known`) are replaced first, as today, so a claim's own values get the
same token as its form fields; the recognisers then run on what is left.

What counts as "recognition failed" (decided here, tested in `tests/unit/`), so the caller
stores and returns nothing (`RecognitionFailed`):

- any exception inside a recogniser or the tokeniser (fail closed, never pass through);
- input the rules were not written for: longer than a fixed limit, or holding control or
  invisible format characters (zero-width spaces, bidi controls) that can split a value so
  no pattern sees it, after Unicode NFKC normalisation;
- a self-check after replacement: a final scan with deliberately loose shapes (a run of
  nine or more digits, an `x@y` handle, a ten-character PAN shape, a 17-character VIN
  shape) outside tokens still matches. This catches a gap between rules rather than
  silently storing it.

Unsure matches are masked, not treated as failures: holding every unsure text for a person
would stall most emails and transcripts (ADR-028 option 3).

## Decision

Option 2, and the failure definition above, as the owner approved on 2026-12-12. The weak
spot of the name rule is recorded in docs/weaknesses.md (W24) and becomes an item of the
accuracy evaluation (the leak-rate metric in PLAN.md 7.2) later; option 3 stays the path if
that measurement falls short.

## Consequences

No new runtime dependency and no model download; CI stays offline-capable. The name rule is
the weak spot (W21): Indian names written in lower case (transcripts, OCR) and single-word
names without a cue are missed, and place and garage names are masked as names, which can
hide a location from extraction. The miss rate per class is measured on generated text with
non-canary values before any recall is claimed. The canaries are never in `app/` (guard test).
English only; Hindi or Tamil text needs a new decision.

- Amended by ADR-094 (owner, 2026-12-14): motor-trade business names and listed places stay
  readable. Amended by ADR-138 (owner, 2026-12-16): misread and near forms of declared
  values, misread shapes of undeclared identifiers, and listed name words in any case are
  tokenised at intake.
