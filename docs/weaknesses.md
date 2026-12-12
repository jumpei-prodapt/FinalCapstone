# Known weaknesses and gaps

Kept current while building. Each entry: what is weak, why it matters, and the plan.
Feeds the release notes, the residual risk register and "exceptions and limitations".

| # | Weakness | Impact | Plan / status |
|---|---|---|---|
| W1 | Free text (claim description, payment reason) is masked only for values the submission itself declares (`app/privacy/text.py`). Unknown names or plates typed into free text stay clear in the database. | A clear value could later reach an LLM prompt or embedding. | Slice 1: text pseudonymiser (Presidio + Indian rules) on all free text; slice 2: the LLM gateway scans every prompt and fails closed. |
| W2 | Slice 0 tests ran on SQLite only. Row locks (`SELECT ... FOR UPDATE`), the audit-chain advisory lock and native enums are untested on PostgreSQL. | Concurrency behaviour (double execution, chain forks) is unverified. | Run `make check-pg` once Docker is up; add concurrent-execution tests marked `postgres`. |
| W3 | The log-hygiene architecture check is a heuristic (it recognises logger calls by name). | A logger call it does not recognise could carry data. | The dynamic leak tests are the real proof; they scan everything the app logs. |
| W4 | A payee change only voids approvals. Out-of-band verification and a second approver are not built yet. | Payee-change fraud is only partly controlled. | Slice 4 (`PAYEE-CHANGE-OOB-TWO-APPROVERS`). |
| W5 | Bearer tokens stored as hashes stand in for SSO. No expiry. | Not production authentication. | Production: SSO (OIDC) with short-lived tokens; declared as a stub in the release notes. |
| W6 | Authority limits (Rs 2 / 5 / 25 lakh, then committee) are our assumption; the PDF gives none. No committee workflow exists. | Payouts above Rs 25 lakh cannot be approved in the prototype. | ADR to record the assumption; committee approval designed only. |
| W7 | Revoked-role test covers open sessions (tokens). There is no result cache yet, so "cached results after revocation" is not exercised. | The PDF names cached results explicitly. | Add the cache case when the copilot caches answers. |
