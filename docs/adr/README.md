# Architecture decisions

Full ADRs (context, options, decision, trade-offs) are written as decisions are made.
Decisions taken so far, to be expanded:

| Id | Decision | Status |
|---|---|---|
| ADR-002 (draft) | Deterministic HMAC tokens per data class plus a Fernet-encrypted vault, so shared accounts and phones can be matched across claims without clear values | decided in slice 0 |
| ADR-007 (draft) | The copilot and LLM never execute privileged actions; payouts go propose → approve → execute, with the execution re-checking approval binding and open investigations | decided in slice 0 |
| ADR-008 (draft) | No rejection value exists for claims (enum and database constraint); an approver rejecting a payment request is separate | decided in slice 0 |
| ADR-009 (draft) | Approvals are bound by a keyed MAC to every payment term and the exact payee; a payee change voids them. Execution re-checks the binding and that the approver is still active and still has the authority, and voids an approval that no longer stands (payment back to proposed). Status changes are compare-and-set; writers lock the claim row first; execution is idempotent through a unique ledger key | decided in slice 0, revised after review |
| ADR-013 (draft) | Money stored as integer paise, exposed as Decimal rupees (no float; avoids SQLite Decimal issues) | decided in slice 0 |
| ADR-014 (draft) | Fast test loop on SQLite (runs anywhere, including agent sandboxes without Docker); full suite on PostgreSQL in CI and `make check-pg` | decided in slice 0 |
| ADR-015 (draft) | Append-only audit log with a SHA-256 hash chain; denials recorded in their own transaction | decided in slice 0 |

Numbering follows the candidate list in PLAN.md section 3; new ids continue from 013.
