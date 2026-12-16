"""AI monitoring for operations (ADR-127): model calls, tokens, cost, latency, holds,
abstentions, denials and input drift (PSI) over a time window.

Everything is computed from what the app already records as numbers, codes and ids: the
trace spans (app/trace_store.py), the audit rows (app/audit.py), the coverage results and
the claims' dates, amounts and codes. No free text is read and no clear value leaves this
package: a claim's features become bin counts before anything is returned.
"""
