"""Generated text that says the claim is rejected is never passed on (red line 2, ADR-077).

The rule is the coverage stage's (app/coverage.py says_rejected): the stems of reject,
deny, decline, repudiate and refuse, read after Unicode folding with invisible characters
removed and real tokens blanked. A copilot answer with such wording is withheld whole; a
summary point is dropped. Nothing is rewritten.
"""

from __future__ import annotations

from app.coverage import says_rejected

# The hold's reason code avoids the words itself, so a scan of a response stays meaningful.
WORDING_WITHHELD = "wording_withheld"

__all__ = ["WORDING_WITHHELD", "says_rejected"]
