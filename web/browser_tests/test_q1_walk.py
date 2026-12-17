"""Q1 (CL-30418) walked in a real browser through the HTMX web UI (ADR-151, evidence E33).

Not part of `make check`: it needs a browser. Run it with

    uv run --group browser python -m pytest -p no:cacheprovider web/browser_tests -q

It seeds its own state in data/web-check/ (never the running demo's data/demo/), starts its
own API with no model key (model stages are held: `llm_unavailable`) and its own web UI on
free ports, then drives Google Chrome (channel "chrome"; set PLAYWRIGHT_CHANNEL="" to use
Playwright's own Chromium after `playwright install chromium`). Screenshots go to
evidence/web-ui/ when WEB_EVIDENCE=1.

The walk (the V3 mock's layout, ADR-151 third revision): pick adjuster_a from the identity
menu → work queue → CL-30418 (stage bar, next action and its owner, masked identifiers) →
run the assessment (standard_review, ₹1,79,000.00) → Coverage and evidence (held without
the key) → Intake documents → open the Copilot drawer, a suggested question fills the box
only, ask (held without the key) → Payment status, the conversation still there, a payout
proposed within the reserve → the
claim's payment approval screen → the approval queue. Every page is checked for the
canary values and for console errors (a CSP violation would be one).
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from contextlib import ExitStack

import pytest
from playwright.sync_api import ConsoleMessage, Page, expect, sync_playwright

from harness.leak_scan import load_canaries
from scripts.demo import launch
from scripts.demo.env import ROOT
from scripts.demo.walk import read_tokens, served

STATE = ROOT / "data" / "web-check"
SHOTS = ROOT / "evidence" / "web-ui"
CANARIES = load_canaries()


def no_clear_values(page: Page) -> None:
    html = page.content()
    leaked = sorted({c.data_class for c in CANARIES if c.value in html})
    assert not leaked, f"clear values in the page: {leaked}"


@pytest.fixture(scope="module")
def web_url() -> Iterator[str]:
    from scripts.demo.seed import seed

    os.environ.pop("OPENAI_API_KEY", None)
    STATE.mkdir(parents=True, exist_ok=True)
    seed(STATE)
    assert read_tokens(STATE), "the seed wrote demo users"
    log_path = STATE / "servers.log"
    with ExitStack() as stack:
        log = stack.enter_context(log_path.open("w", encoding="utf-8"))
        api_url = stack.enter_context(served(STATE, launch.pick_port(8150), 120.0, log))
        port = launch.pick_port(8750)
        web = launch.Child(
            "web UI",
            [sys.executable, "-m", "web.serve", "--host", launch.HOST, "--port", str(port)],
            launch.web_env(dict(os.environ), api_url, STATE / "tokens.json"),
        )
        web.start(log)
        stack.callback(launch.stop, [web])
        url = f"http://{launch.HOST}:{port}"
        launch.wait_ready([(web, lambda: launch.web_ready(url))], timeout=60)
        yield url


@pytest.mark.timeout(600)
def test_q1_walk_in_the_browser(web_url: str) -> None:
    keep = os.environ.get("WEB_EVIDENCE") == "1"
    channel = os.environ.get("PLAYWRIGHT_CHANNEL", "chrome") or None
    errors: list[str] = []
    step = 0

    def shot(page: Page, name: str) -> None:
        nonlocal step
        step += 1
        no_clear_values(page)
        if keep:
            SHOTS.mkdir(parents=True, exist_ok=True)
            page.screenshot(
                path=str(SHOTS / f"q1-{step:02d}-{name}.png"), full_page=True, caret="initial"
            )

    def on_console(message: ConsoleMessage) -> None:
        if message.type == "error":
            errors.append(f"step {step}: {message.text[:160]}")

    with sync_playwright() as p:
        browser = p.chromium.launch(channel=channel, headless=True)
        page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
        page.on("console", on_console)
        page.set_default_timeout(30_000)

        page.goto(web_url + "/")
        expect(page.get_by_text("Pick a demo identity")).to_be_visible()
        page.get_by_test_id("identity-form").locator("summary").click()
        page.locator('button[data-user="adjuster_a"]').click()
        expect(page.get_by_test_id("acting-as")).to_have_text("adjuster_a")
        worklist = page.get_by_test_id("worklist")
        expect(worklist.get_by_role("link", name="CL-30418")).to_be_visible()
        expect(page.get_by_role("columnheader")).to_have_count(0)  # the mock's rows, no table
        shot(page, "work-queue")

        worklist.get_by_role("link", name="CL-30418").click()
        expect(page.get_by_test_id("claim-id")).to_have_text("CL-30418")
        expect(page.get_by_test_id("stagebar")).to_be_visible()
        expect(page.get_by_test_id("waiting-on")).to_contain_text("Next action")
        expect(page.get_by_test_id("selected-claim")).to_contain_text("CL-30418")
        page.get_by_text("Masked identifiers").click()
        expect(page.get_by_test_id("masked-identifiers")).to_contain_text("Policy number")
        shot(page, "claim-details")

        page.get_by_role("button", name="Run assessment").click()
        expect(page.get_by_test_id("recommendation")).to_have_text("standard_review")
        expect(page.get_by_test_id("reserve")).to_contain_text("₹1,79,000.00")
        shot(page, "assessment")

        page.get_by_role("tab", name="Coverage and evidence").click()
        expect(page.locator("#tab-coverage")).to_have_attribute("aria-selected", "true")
        # No hx-push-url: the history cache is off, so the URL stays the claim's (ADR-151).
        expect(page).to_have_url(f"{web_url}/claims/CL-30418")
        page.get_by_role("button", name="Run coverage check").click()
        expect(page.locator('[data-code="llm_unavailable"]').first).to_be_visible()
        shot(page, "coverage-held-without-key")

        page.get_by_role("tab", name="Intake documents").click()
        expect(page.get_by_test_id("documents")).to_be_visible()
        assert page.get_by_test_id("documents").locator(".touchrow").count() >= 1
        shot(page, "intake-documents")

        # The Copilot drawer: opened from the header, a suggested question only fills the box.
        expect(page.get_by_test_id("copilot-panel")).to_be_hidden()
        page.get_by_test_id("open-copilot").click()
        expect(page.get_by_test_id("copilot-panel")).to_be_visible()
        page.get_by_text("What documents are missing for this claim?").click()
        expect(page.locator("#copilot-input")).to_have_value(
            "What documents are missing for this claim?"
        )
        expect(page.locator("#cp-turns")).to_be_empty()
        page.get_by_role("button", name="Ask", exact=True).click()
        expect(page.locator('#cp-turns [data-code="llm_unavailable"]')).to_be_visible()
        expect(page.locator("#copilot-input")).to_have_value("")
        shot(page, "copilot-held-without-key")

        # The conversation stays while the tabs change (they swap; the page is not reloaded).
        page.get_by_role("tab", name="Payment status").click()
        expect(page.get_by_test_id("tab-payments")).to_be_visible()
        expect(page.locator("#tab-payments")).to_have_attribute("aria-selected", "true")
        expect(page.locator('[role="tab"][aria-selected="true"]')).to_have_count(1)
        expect(page.locator("#cp-turns .cp-turn.user")).to_have_count(1)
        shot(page, "payment-status-with-copilot")

        # Propose a payout within the reserve, so the approval page has one to compare.
        page.locator("details:has([data-testid=propose-form]) > summary").click()
        page.get_by_test_id("propose-form").locator('input[name="amount"]').fill("150000.00")
        page.get_by_role("button", name="Propose payout").click()
        expect(page.locator("#tab-body .msg.ok[data-code=done]")).to_be_visible()

        page.goto(web_url + "/claims/CL-30418/approval")
        expect(page.get_by_test_id("claim-id")).to_have_text("CL-30418")
        expect(page.get_by_test_id("amounts")).to_contain_text("1,50,000.00")
        expect(page.locator('input[name="checked"]')).to_be_visible()
        expect(page.get_by_test_id("check-not-recorded")).to_be_visible()
        shot(page, "payment-approval")

        page.goto(web_url + "/approvals")
        expect(page.get_by_test_id("approval-queue")).to_be_visible()
        shot(page, "approval-queue")
        # The language switch: the same claim in Japanese, codes unchanged, then back.
        page.goto(web_url + "/claims/CL-30418")
        page.get_by_test_id("lang-switch").get_by_role("button", name="日本語").click()
        expect(page.get_by_test_id("waiting-on")).to_contain_text("次の作業")
        expect(page.get_by_test_id("claim-id")).to_have_text("CL-30418")
        shot(page, "claim-details-japanese")
        page.get_by_test_id("lang-switch").get_by_role("button", name="EN").click()
        expect(page.get_by_test_id("waiting-on")).to_contain_text("Next action")

        stored = page.evaluate("Object.keys(window.localStorage).length")
        assert stored == 0, "htmx kept a page in localStorage (history cache must be off)"

        browser.close()
    assert not errors, f"browser console errors (a CSP violation is one): {errors}"
