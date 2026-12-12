# Architecture decisions

Full ADRs (context, options, decision, trade-offs) are written as decisions are made.
Decisions taken so far, to be expanded:

| Id | Decision | Status |
|---|---|---|
| ADR-002 (draft) | Deterministic HMAC tokens per data class plus a Fernet-encrypted vault, so shared accounts and phones can be matched across claims without clear values | decided in slice 0 |
| ADR-007 (draft) | The copilot and LLM never execute privileged actions; payouts go propose → approve → execute, with the execution re-checking approval binding and open investigations | decided in slice 0 |
| ADR-008 (draft) | No rejection value exists for claims (enum and database constraint); an approver rejecting a payment request is separate | decided in slice 0 |
| ADR-009 (draft) | Approvals carry a keyed MAC over every payment term, the exact payee and the approver's identity; a payee change voids them. Execution re-checks the binding and that the approver is still active and still has the authority, and voids an approval that no longer stands (payment back to proposed). Every change that can move money locks the claim first; status changes are compare-and-set; execution is idempotent through a unique ledger key. Excluded roles are refused before any payment is read | decided in slice 0, revised after two reviews |
| ADR-013 (draft) | Money stored as integer paise, exposed as Decimal rupees (no float; avoids SQLite Decimal issues) | decided in slice 0 |
| ADR-014 (draft) | Fast test loop on SQLite (runs anywhere, including agent sandboxes without Docker); full suite on PostgreSQL in CI and `make check-pg` | decided in slice 0 |
| ADR-015 (draft) | Append-only audit log: SHA-256 chain over gap-free sequence numbers and content, with a chain-head row that serialises appends and lets verification detect dropped newest rows; denials recorded in their own transaction | decided in slice 0, revised after review |
| ADR-016 (draft) | Idempotency keys belong to one caller and one operation; neither the key nor the body is stored (keyed MACs), and money is canonicalised before fingerprinting | decided in slice 0 |
| ADR-017 (draft) | Untrusted identifiers and codes are validated before use: claim and payment ids in paths, policy clause references and investigation reason codes are fixed formats or enums, validation errors report only known field names, and the access log records route templates, not raw paths | decided in slice 0 |
| ADR-018 (draft) | Python 3.13 for the application. 3.12 is security-only and ends 2028-10; 3.13 ends 2029-10. 3.14 (ends 2030-10) was rejected for now because PaddleOCR, the fallback OCR engine, has no 3.14 build (paddlepaddle 3.3.1 ships cp39–cp313); 3.15 because some planned libraries do not resolve on macOS yet. EgoBlur requires Python below 3.13, so it can only run in a separate worker. Measured before the switch: `make check` passed unchanged on 3.13 and 3.14, and all planned libraries ship wheels for 3.13 on Linux x86_64 and macOS arm64. Revisit 3.14 when paddlepaddle supports it or OCR moves to a managed service | decided 2026-12-12 |

Numbering follows the candidate list in PLAN.md section 3; new ids continue from 013.
