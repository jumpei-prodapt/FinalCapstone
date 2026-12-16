"""Fraud correlation (ADR-049, ADR-050, ADR-145): deterministic checks that give candidates for
investigation with a reason code and the claims they connect to, never verdicts.

No LLM and no ground truth: the checks read intake's photo warnings, the garages'
estimates against the market rates, the payment workflow's voided approvals, and the
tokens of the claimants' payee accounts and phones across claims.
"""

from app.fraud import models as models  # noqa: E402 - registers the tables with Base
