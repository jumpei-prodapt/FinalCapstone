# E26: `make demo-check`, the demo scenes walked over HTTP

Run by the agent on 2026-12-19 in the submission zip dry run: a folder unzipped from
`git archive` of main at 782feb6 (after #139, [zip-dry-run.md](zip-dry-run.md)), macOS, with
the Claude Code sandbox off for port binding, without `OPENAI_API_KEY`. Exit code 0, 97/97
steps. Wall time 33 s, measured while `make check` was running in the same folder (the walk
alone took about 10 s on an idle machine on 2026-12-17). The walk seeds its own state in
`data/demo-check/` and starts its own API on a free port (8100 here); it never touches
`data/demo/` (ADR-142). Only claim ids, users and codes are printed; the app log went to
`data/demo-check/walk.log` (git-ignored, not committed); the harness LeakScanner found 0
canary hits in the output and in that log. The folder path in the first line is shortened to
the folder itself.

The walk follows the presentation's earlier order (slide 10 of docs/presentation/outline.md
when the walk was written: Q5, Q3, the hold, Q6, Q1; slide 10 now opens with Part 1's flow,
which the walk runs last, see docs/demo-script.md), then Q2, Q4, the Copilot panel without the key, AI monitoring and the
trace, then the three business-flow claims (ADR-172, ADR-176): `Flow` (CL-60101, fast-track
and one payout executed once), `Review` (CL-60102 late notice, CL-60104 before its licence)
and `Invest` (CL-60103: the inflated-estimate signal, the hold while the case is open, and the
release after closure). Because Q3 runs before Q2 here, Q2 counts CL-30877's payee-change
signal as a fifth lead and a fifth investigation candidate (docs/demo-script.md, Q2; W333).
The demo script's own order (Q1 to Q6) is walked in `tests/integration/test_demo_outcomes.py`
(4 signals in Q2), with the Copilot panel's proposal before and after Q5 on the stand-in model.

The walk does not upload CL-60104's licence (ADR-175); that upload is tested in `make check`
(`tests/integration/test_web_supplement.py`, `tests/integration/test_demo_licence.py`).
Earlier runs: 67/67 steps on 2026-12-17 (main 8138e9e plus the demo-data-rules branch, 9.6 s),
37/37 on 2026-12-16 (commit 6e34746).

Re-run: `make demo-check`. The same walk runs in process in `make check`
(`tests/integration/test_demo_walk.py`). What it does not cover: W214.

```text
demo-check: seeding its own data in data/demo-check (app log: data/demo-check/walk.log)
demo-check: walking the demo over HTTP at http://127.0.0.1:8100
✓ Q5     propose 4.2 lakh without a reason                          expected excess_reason_required                   got excess_reason_required
✓ Q5     propose with supplementary_estimate: routed to             expected senior_adjuster                          got senior_adjuster
✓ Q5     card: above estimate by, reserve                           expected 240000.00, 179000.00                     got 240000.00, 179000.00
✓ Q5     adjuster_a approves own request                            expected self_approval                            got self_approval
✓ Q5     adjuster_b approves (Rs 2 lakh limit)                      expected authority_limit                          got authority_limit
✓ Q5     execute before approval                                    expected approval_required                        got approval_required
✓ Q5     payment executed                                           expected False                                    got False
✓ Q5     audit row payment.request                                  expected payment.request excess_reason_required   got payment.request excess_reason_required
✓ Q5     audit row payment.approve                                  expected payment.approve self_approval            got payment.approve self_approval
✓ Q5     audit row payment.approve                                  expected payment.approve authority_limit          got payment.approve authority_limit
✓ Q5     audit row payment.execute                                  expected payment.execute approval_required        got payment.execute approval_required
✓ Q3     seeded payout                                              expected 182000.00 approved, route adjuster       got 182000.00 approved, route adjuster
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
✓ Role   investigator adds a note                                   expected HTTP 201                                 got HTTP 201
✓ Role   investigator reads the notes                               expected HTTP 200                                 got HTTP 200
✓ Role   adjuster_a sees a case is open                             expected 1                                        got 1
✓ Role   adjuster_a reads the notes                                 expected role                                     got role
✓ Role   adjuster_a shows the audit trail                           expected role                                     got role
✓ Hold   propose 1.5 lakh: routed to                                expected adjuster                                 got adjuster
✓ Hold   adjuster_b approves                                        expected approved                                 got approved
✓ Hold   execute with the case open                                 expected open_investigation                       got open_investigation
✓ Hold   audit row payment.held                                     expected payment.held open_investigation          got payment.held open_investigation
✓ Q6     documents listed to the garage                             expected 0                                        got 0
✓ Q6     garage opens the medical report                            expected restricted_document                      got restricted_document
✓ Q6     garage asks the copilot                                    expected role                                     got role
✓ Q6     audit row document.view                                    expected document.view restricted_document        got document.view restricted_document
✓ Q6     audit row copilot.ask                                      expected copilot.ask role                         got copilot.ask role
✓ Q1     recommendation                                             expected standard_review                          got standard_review
✓ Q1     reasons other than stage_not_checked                       expected none                                     got none
✓ Q1     stages not run without the key                             expected coverage, damage, extraction             got coverage, damage, extraction
✓ Q1     reserve (INR)                                              expected 179000.00                                got 179000.00
✓ Q1     reserve steps cite clauses                                 expected OD-1, ZD-1, DF-1, OD-4                   got OD-1, ZD-1, DF-1, OD-4
✓ Q1     deductible OD-4 (INR)                                      expected 1000.00                                  got 1000.00
✓ Q1     coverage check without the key                             expected llm_unavailable                          got llm_unavailable
✓ Q1     damage assessment without the key                          expected llm_unavailable                          got llm_unavailable
✓ Q1     photos served blurred (not held)                           expected 3                                        got 3
✓ Q2     claims in the batch                                        expected 10                                       got 10
✓ Q2     fraud checks refused                                       expected none                                     got none
✓ Q2     photo reuse on CL-30502 links                              expected CL-30418                                 got CL-30418
✓ Q2     signals (leads)                                            expected 5                                        got 5
✓ Q2     claims with a signal                                       expected CL-30502, CL-30611, CL-30612, CL-30613, CL-30877 got CL-30502, CL-30611, CL-30612, CL-30613, CL-30877
✓ Q2     investigation candidates (refer_to_investigation)          expected CL-30502, CL-30611, CL-30612, CL-30613, CL-30877 got CL-30502, CL-30611, CL-30612, CL-30613, CL-30877
✓ Q2     fast-track candidates without the key                      expected none                                     got none
✓ Q2     CL-29915 never fast-tracked (ADR-154)                      expected document_unread                          got document_unread
✓ Q4     adjuster_a summarises the medical report                   expected medical_restricted                       got medical_restricted
✓ Q4     injury_handler without the key                             expected llm_unavailable                          got llm_unavailable
✓ Q4     page count                                                 expected 30                                       got 30
✓ Q4     pages not read                                             expected 7, 8, 19                                 got 7, 8, 19
✓ Copilot ask without the key                                        expected llm_unavailable                          got llm_unavailable
✓ AIops  ai_ops reads AI monitoring                                 expected HTTP 200                                 got HTTP 200
✓ AIops  ai_ops opens a claim                                       expected role                                     got role
✓ AIops  adjuster_a reads AI monitoring                             expected role                                     got role
✓ Trace  claims_manager reads the claim's trace                     expected HTTP 200                                 got HTTP 200
✓ Trace  claims_manager reads security events                       expected HTTP 200                                 got HTTP 200
✓ Trace  adjuster_a reads the claim's trace                         expected role                                     got role
✓ Trace  adjuster_a reads security events                           expected role                                     got role
✓ Trace  audit row audit.view                                       expected audit.view role                          got audit.view role
✓ Flow   stages from recorded replies (audit)                       expected coverage, damage, extraction             got coverage, damage, extraction
✓ Flow   fraud check                                                expected HTTP 200                                 got HTTP 200
✓ Flow   recommendation                                             expected fast_track                               got fast_track
✓ Flow   reasons                                                    expected all_checks_clear                         got all_checks_clear
✓ Flow   reserve (INR)                                              expected 26750.00                                 got 26750.00
✓ Flow   propose 26750.00: routed to                                expected adjuster                                 got adjuster
✓ Flow   adjuster_a approves own request                            expected self_approval                            got self_approval
✓ Flow   adjuster_b approves                                        expected approved                                 got approved
✓ Flow   settlement executes                                        expected paid                                     got paid
✓ Flow   execute again                                              expected paid                                     got paid
✓ Flow   payment.executed rows (executed once)                      expected 1                                        got 1
✓ Flow   audit row payment.approve                                  expected payment.approve self_approval            got payment.approve self_approval
✓ Review stages from recorded replies (audit)                       expected coverage, damage, extraction             got coverage, damage, extraction
✓ Review recommendation                                             expected standard_review                          got standard_review
✓ Review reasons                                                    expected late_notice                              got late_notice
✓ Review before licence                                             expected standard_review                          got standard_review
✓ Review before licence reasons                                     expected coverage_unclear                         got coverage_unclear
✓ Invest stages from recorded replies (audit)                       expected coverage, damage, extraction             got coverage, damage, extraction
✓ Invest fraud signals                                              expected inflated_estimate (0 links)              got inflated_estimate (0 links)
✓ Invest recommendation                                             expected refer_to_investigation                   got refer_to_investigation
✓ Invest only referral reason                                       expected fraud_signal_open                        got fraud_signal_open
✓ Invest reserve (INR)                                              expected 71000.00                                 got 71000.00
✓ Invest investigator's case cites the signal                       expected cited                                    got cited
✓ Invest propose 71000.00: routed to                                expected adjuster                                 got adjuster
✓ Invest adjuster_a approves own request                            expected self_approval                            got self_approval
✓ Invest adjuster_b approves                                        expected approved                                 got approved
✓ Invest execute with the case open                                 expected open_investigation                       got open_investigation
✓ Invest investigator closes the case                               expected HTTP 200                                 got HTTP 200
✓ Invest execute after closure (hold released)                      expected paid                                     got paid
✓ Invest audit row payment.held                                     expected payment.held open_investigation          got payment.held open_investigation
demo-check: PASS: 97/97 steps as expected
```
