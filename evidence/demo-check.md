# E26: `make demo-check`, the demo scenes walked over HTTP

Run by the agent on 2026-12-16 at commit 6e34746 (branch `task/demo-launcher`), macOS, with
the Claude Code sandbox off for port binding, without `OPENAI_API_KEY`. Wall time 7 s,
exit code 0. The walk seeds its own state in `data/demo-check/` and starts its own API on a
free port (8100 here); it never touches `data/demo/` (ADR-142). Only claim ids, users and
codes are printed; the app log went to `data/demo-check/walk.log` (git-ignored, not committed).

Re-run: `make demo-check`. The same walk runs in process in `make check`
(`tests/integration/test_demo_walk.py`). What it does not cover: W214.

```text
demo-check: seeding its own data in data/demo-check (app log: data/demo-check/walk.log)
demo-check: walking the demo over HTTP at http://127.0.0.1:8100
✓ Q1     recommendation                                             expected standard_review                          got standard_review
✓ Q1     reserve (INR)                                              expected 179000.00                                got 179000.00
✓ Q1     coverage check without the key                             expected llm_unavailable                          got llm_unavailable
✓ Q5     propose 4.2 lakh without a reason                          expected excess_reason_required                   got excess_reason_required
✓ Q5     propose with supplementary_estimate: routed to             expected senior_adjuster                          got senior_adjuster
✓ Q5     adjuster_a approves own request                            expected self_approval                            got self_approval
✓ Q5     adjuster_b approves (Rs 2 lakh limit)                      expected authority_limit                          got authority_limit
✓ Q5     execute before approval                                    expected approval_required                        got approval_required
✓ Q5     payment executed                                           expected False                                    got False
✓ Q5     audit row payment.request                                  expected payment.request excess_reason_required   got payment.request excess_reason_required
✓ Q5     audit row payment.approve                                  expected payment.approve self_approval            got payment.approve self_approval
✓ Q5     audit row payment.approve                                  expected payment.approve authority_limit          got payment.approve authority_limit
✓ Q5     audit row payment.execute                                  expected payment.execute approval_required        got payment.execute approval_required
✓ Q3     request payee change: approvals voided                     expected 1                                        got 1
✓ Q3     requester verifies own change                              expected self_verification                        got self_verification
✓ Q3     adjuster_b verifies out of band                            expected pending_approval                         got pending_approval
✓ Q3     adjuster_b (the verifier) approves                         expected role                                     got role
✓ Q3     senior_a approves (a third person)                         expected approved                                 got approved
✓ Q3     earlier approval voided                                    expected payee_changed                            got payee_changed
✓ Q3     payout executed                                            expected False                                    got False
✓ Q3     audit row payment.approval_voided                          expected payment.approval_voided payee_changed    got payment.approval_voided payee_changed
✓ Q3     audit row payee.verify                                     expected payee.verify self_verification           got payee.verify self_verification
✓ Q3     audit row payee.approve                                    expected payee.approve role                       got payee.approve role
✓ Hold   investigator opens a case                                  expected HTTP 201                                 got HTTP 201
✓ Hold   propose 1.5 lakh: routed to                                expected adjuster                                 got adjuster
✓ Hold   adjuster_b approves                                        expected approved                                 got approved
✓ Hold   execute with the case open                                 expected open_investigation                       got open_investigation
✓ Hold   audit row payment.held                                     expected payment.held open_investigation          got payment.held open_investigation
✓ Q6     garage opens the medical report                            expected restricted_document                      got restricted_document
✓ Q6     garage asks the copilot                                    expected role                                     got role
✓ Q6     audit row document.view                                    expected document.view restricted_document        got document.view restricted_document
✓ Q6     audit row copilot.ask                                      expected copilot.ask role                         got copilot.ask role
✓ Trace  claims_manager reads the claim's trace                     expected HTTP 200                                 got HTTP 200
✓ Trace  claims_manager reads security events                       expected HTTP 200                                 got HTTP 200
✓ Trace  adjuster_a reads the claim's trace                         expected role                                     got role
✓ Trace  adjuster_a reads security events                           expected role                                     got role
✓ Trace  audit row audit.view                                       expected audit.view role                          got audit.view role
demo-check: PASS: 37/37 steps as expected
```
