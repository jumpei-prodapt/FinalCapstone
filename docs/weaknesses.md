# Known weaknesses and gaps

Kept current while building. Each entry: what is weak, why it matters, and the plan.
Feeds the release notes, the residual risk register and "exceptions and limitations".

| # | Weakness | Impact | Plan / status |
|---|---|---|---|
| W1 | Free text (claim description, payment reason) is masked only for values the submission itself declares (`app/privacy/text.py`). Unknown names or plates typed into free text stay clear in the database. | A clear value could later reach an LLM prompt or embedding. | Slice 1: text pseudonymiser (Presidio + Indian rules) on all free text; slice 2: the LLM gateway scans every prompt and fails closed. |
| W2 | Slice 0 tests ran on SQLite only. The claim-row locks that serialise approval, payee change, investigation and execution per claim (`SELECT ... FOR UPDATE`), the audit-chain advisory lock and native enums are untested on PostgreSQL. On SQLite, compare-and-set status changes and the unique ledger key still prevent a stale overwrite and a double payout, but a check-then-write window remains (for example an investigation opened between execution's check and its write). | Concurrency on the production database is unverified. | Run `make check-pg` once Docker is up; add threaded concurrency tests marked `postgres`. |
| W3 | The log-hygiene architecture check is a heuristic (it recognises logger calls by name). | A logger call it does not recognise could carry data. | The dynamic leak tests are the real proof; they scan everything the app logs. |
| W4 | A payee change only voids approvals. Out-of-band verification and a second approver are not built yet. | Payee-change fraud is only partly controlled. | Slice 4 (`PAYEE-CHANGE-OOB-TWO-APPROVERS`). |
| W5 | Bearer tokens stored as hashes stand in for SSO. No expiry. | Not production authentication. | Production: SSO (OIDC) with short-lived tokens; declared as a stub in the release notes. |
| W6 | Authority limits (Rs 2 / 5 / 25 lakh, then committee) are our assumption; the PDF gives none. No committee workflow exists. | Payouts above Rs 25 lakh cannot be approved in the prototype. | ADR to record the assumption; committee approval designed only. |
| W7 | Revoked-role test covers open sessions (tokens). There is no result cache yet, so "cached results after revocation" is not exercised. | The PDF names cached results explicitly. | Add the cache case when the copilot caches answers. |
| W8 | The first independent review (Codex, gpt-6.3-astra) was cut off by the provider's safety filter before its report. Only its probe output was seen; it showed four defects, now fixed with regression tests (`tests/integration/test_review_findings.py`). | Other findings it may have had are unknown. | Re-run the review with neutral wording on the fixed code. |
| W9 | Approval binding uses a keyed MAC over the payment terms and payee tokens. Someone with write access to the database and the pepper could forge it; the hash-chained audit log would still show the missing approval. | Insider with database and key access. | Production: keys in a KMS, database writes only through the service account, audit log shipped to append-only storage. |
