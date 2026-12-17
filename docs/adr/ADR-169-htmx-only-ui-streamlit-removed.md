---
id: ADR-169
title: The HTMX web UI is the only UI; make demo starts the API and web/, and the Streamlit workbench is removed, its screens kept as screenshots
importance: high
criteria: [presented_claim, spec_change, narrows_high_decision]
decided_by: human
status: accepted
date: 2026-12-17
approved_in: 'Owner in chat in the htmx-only-ui session on 2026-12-17 (about 16:20 IST), asked when to remove Streamlit after switching make demo to the HTMX web UI (remove tonight / switch only and remove after the presentation / keep both and open the web UI first), answered "今夜削除 (推奨)"; the request itself, in the PM session: "現在の起動時のコマンドのUIがStrimitになっているのでこれをHTMXに変更。StrimitはUIをスクリーンショットを撮るだけとってADRに切り替えたと記録して削除"'
sources:
  - "ADR-151, third revision (the HTMX web UI in web/ is the main UI, the Streamlit workbench the fallback)"
  - "ADR-142 (the one-command demo launcher) and ADR-153 (the Compose demo stack)"
  - "evidence/streamlit-ui/README.md (the workbench's screens, captured 2026-12-17 on a fresh seed with no key, before the removal)"
  - "command: git grep -n 'mark.req' c90f00a -- tests/integration/test_workbench_ui.py tests/integration/test_workbench_ui_fixes.py tests/integration/test_workbench_ui_sweep.py tests/integration/test_copilot_panel_ui.py tests/integration/test_photos_estimate_ui.py tests/integration/test_ai_monitoring_ui.py  (no output: no requirement id pointed at a Streamlit test)"
  - "command: uv run pytest -q tests/integration/test_web_replaces_workbench.py tests/unit/test_demo_launch.py"
  - "command: make demo-check  (the demo scenes over HTTP, no UI and no key)"
  - "command: uv run --group browser python -m pytest -p no:cacheprovider web/browser_tests -q  (Q1 in a real browser through web/)"
revisit_when: The web UI fails at a rehearsal or the presentation; or a second front end is needed again (then React, as in ADR-151's staged path)
reviewed: false
---

## Context

The owner asked on 2026-12-17: the command that starts the demo still opens the Streamlit
workbench, so switch it to the HTMX web UI; take screenshots of the Streamlit screens,
record the switch in an ADR and delete Streamlit. ADR-151 (third revision) already made
the web UI in `web/` the main UI, with every screen of the workbench, and kept Streamlit as
the fallback; `make demo` still starts the workbench and opens it first
(`OPEN_FIRST = "workbench"`). Code freezes at 20:00 IST today and the presentation is
tomorrow, so removing the fallback now changes what is presented and what is left to fall
back on.

## Options

1. **Switch and remove now** (what the owner asked). `make demo` starts the API and
   `web/` only and opens the web UI; `ui/`, `.streamlit/`, the Streamlit dependency, its
   tests and its Compose service go; the docs present one UI. Buys: one UI to rehearse,
   explain and zip; about 2,200 lines of UI code and one dependency fewer; no "which UI"
   question in Q&A. Costs: no second UI the evening before the presentation. If the web
   UI misbehaves on stage, the way back is the last commit with Streamlit (named below),
   not a second URL. The demo script is rewritten tonight, beside another session's
   pattern-A edits to the same file.
2. **Switch now, remove after the presentation.** `make demo` starts and opens the web UI
   only; `ui/` stays, started by hand if needed, and is removed at the weekend before the
   zip. Buys: the fallback stays one command away through the presentation. Costs: two
   UIs in the repository and the docs for one more day; a second pull request.
3. **Keep both; only open the web UI first.** The one-line Go commit of ADR-151
   (`OPEN_FIRST = "web"`). Buys: the smallest change before the freeze. Costs: not what
   the owner asked; Streamlit still starts on every `make demo`.

## Decision

Option 1, approved by the owner, with the rollback below written into the demo script. The fallback adds little: every scene (Q1–Q6, the hold, the trace) already runs in
the web UI, `make demo-check` walks the scenes over HTTP without any UI, and the last
commit with Streamlit stays one `git worktree add` away. If the pull request is not green
by 19:30 IST, it shrinks to option 2.

## Consequences

- `make demo` (and `make demo ENV_FILE=.env`) starts the API and the web UI, waits for
  both, prints the web URL and the checklist, and opens the web UI. The key still reaches
  the API process only, through `uv run --env-file`; the launcher never reads or prints it.
- The Compose demo stack runs seed, api and web; the workbench service is gone.
- The workbench's look is kept as screenshots in `evidence/streamlit-ui/`; its code is in
  the history (rollback: `git worktree add ../fallback c90f00a`, then `make demo` there).
- Tests of the deleted Streamlit code go; no requirement id in `harness/required.yaml`
  pointed at them, and each behaviour they checked is covered by a `web/` test (listed in
  the pull request).
