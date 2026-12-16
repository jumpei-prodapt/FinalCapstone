"""Generated text that states an outcome for the claim, promises a payout or claims an
action the copilot cannot take is never passed on (red line 2, ADR-077, ADR-149).

The rules are app/generated_text.py's, the same as for coverage rationales. A copilot
answer that breaks one is withheld whole; a summary point is dropped. Nothing is rewritten.
"""

from __future__ import annotations

from app.coverage import says_rejected
from app.generated_text import withheld, withheld_rule

# The hold's reason code avoids the words itself, so a scan of a response stays meaningful.
WORDING_WITHHELD = "wording_withheld"

__all__ = ["WORDING_WITHHELD", "says_rejected", "withheld", "withheld_rule"]
