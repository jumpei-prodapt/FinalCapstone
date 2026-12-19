"""Q1 (CL-30418) walked in a real browser through the HTMX web UI (ADR-151, evidence E33).

Not part of `make check`: it needs a browser. Run it with

    uv run --group browser python -m pytest -p no:cacheprovider web/browser_tests -q

It seeds its own state in data/web-check/ (never the running demo's data/demo/), starts its
own API with no model key (pattern B: recorded replies where recorded, ADR-179) and its own web UI on
free ports, then drives Google Chrome (channel "chrome"; set PLAYWRIGHT_CHANNEL="" to use
Playwright's own Chromium after `playwright install chromium`). Screenshots go to
evidence/web-ui/ when WEB_EVIDENCE=1.

The walk (the redesign, ADR-151 third revision): pick adjuster_a → My work → select
CL-30418 (its step and next step beside the list) → Run assessment → the claim (stepper,
what it waits on, whose turn; masked identifiers) → compute recommendation and reserve
(standard_review, ₹1,79,000.00) → Evidence tab: coverage (the recorded reply, badged) and the
documents → Payout tab → a suggested Copilot question fills the box only → ask (held
without the key). Every page is checked for the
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
        page.select_option("#username", "adjuster_a")
        page.get_by_role("button", name="Switch").click()
        expect(page.get_by_test_id("acting-as")).to_have_text("adjuster_a")
        worklist = page.get_by_test_id("worklist")
        expect(worklist.get_by_role("link", name="CL-30418")).to_be_visible()
        shot(page, "my-work")

        # List and detail: the claim's summary and its one next step beside the list.
        worklist.get_by_role("link", name="CL-30418").click()
        expect(page.get_by_test_id("chosen")).to_contain_text("CL-30418")
        shot(page, "my-work-selected")
        page.get_by_test_id("chosen").get_by_role("link", name="Run assessment").click()
        expect(page.get_by_test_id("claim-id")).to_have_text("CL-30418")
        expect(page.get_by_test_id("stepper")).to_be_visible()
        expect(page.get_by_test_id("waiting-on")).to_contain_text("Waiting on")
        page.get_by_text("Masked identifiers").click()
        expect(page.get_by_test_id("masked-identifiers")).to_contain_text("Policy number")
        shot(page, "claim")

        page.get_by_role("button", name="Compute recommendation and reserve").click()
        expect(page.get_by_test_id("recommendation")).to_have_text("standard_review")
        expect(page.get_by_test_id("reserve")).to_contain_text("₹1,79,000.00")
        shot(page, "recommendation-reserve")

        page.get_by_role("tab", name="Evidence").click()
        expect(page.locator("#tab-coverage")).to_have_attribute("aria-selected", "true")
        # No hx-push-url: the history cache is off, so the URL stays the claim's (ADR-151).
        expect(page).to_have_url(f"{web_url}/claims/CL-30418?tab=assessment")
        page.get_by_role("button", name="Run coverage check").click()
        expect(page.get_by_test_id("coverage-results")).to_contain_text("within_policy_period")
        expect(page.get_by_test_id("recorded-reply").first).to_be_visible()
        shot(page, "coverage-recorded-without-key")

        # Documents and photos are in the Evidence tab with the coverage check.
        expect(page.get_by_test_id("documents")).to_be_visible()
        assert page.get_by_test_id("documents").locator("tbody tr").count() >= 1
        shot(page, "documents")

        page.get_by_role("tab", name="Payout").click()
        expect(page.get_by_test_id("tab-payments")).to_be_visible()
        expect(page.locator("#tab-payments")).to_have_attribute("aria-selected", "true")
        expect(page.locator('[role="tab"][aria-selected="true"]')).to_have_count(1)
        shot(page, "payouts")

        page.get_by_text("What documents are missing for this claim?").click()
        expect(page.locator("#copilot-input")).to_have_value(
            "What documents are missing for this claim?"
        )
        expect(page.locator("#copilot-answer")).to_be_empty()
        page.get_by_role("button", name="Ask").click()
        expect(page.locator('#copilot-answer [data-code="llm_unavailable"]')).to_be_visible()
        shot(page, "copilot-held-without-key")
        stored = page.evaluate("Object.keys(window.localStorage).length")
        assert stored == 0, "htmx kept a page in localStorage (history cache must be off)"

        browser.close()
    assert not errors, f"browser console errors (a CSP violation is one): {errors}"


@pytest.mark.timeout(600)
def test_p2_screens_in_the_browser(web_url: str) -> None:
    """The redesign's second part: the new claim in five steps, the payee change opening on
    the step it waits for, a party's own view, and the oversight screens in Japanese."""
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
                path=str(SHOTS / f"p2-{step:02d}-{name}.png"), full_page=True, caret="initial"
            )

    def on_console(message: ConsoleMessage) -> None:
        if message.type == "error":
            errors.append(f"step {step}: {message.text[:160]}")

    def act_as(page: Page, user: str) -> None:
        page.locator("details.menu > summary").click()
        page.select_option("#username", user)
        page.get_by_role("button", name="Switch").click()
        expect(page.get_by_test_id("acting-as")).to_have_text(user)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel=channel, headless=True)
        page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
        page.on("console", on_console)
        page.set_default_timeout(30_000)

        page.goto(web_url + "/intake")
        page.select_option("#username", "intake_agent")
        page.get_by_role("button", name="Switch").click()
        page.goto(web_url + "/intake")
        expect(page.get_by_test_id("intake-form")).to_be_visible()
        for anchor in ("step-incident", "step-vehicle", "step-claimant", "step-payee"):
            expect(page.locator(f"#{anchor}")).to_be_visible()
        shot(page, "new-claim-steps")

        # The payee change: adjuster_a asks, adjuster_b finds the verify step open.
        act_as(page, "adjuster_a")
        page.goto(web_url + "/claims/CL-30877?tab=payee")
        expect(page.get_by_test_id("payee-steps")).to_be_visible()
        page.get_by_role("button", name="Request change").click()
        expect(page.get_by_test_id("payee-open")).to_contain_text("v2")
        act_as(page, "adjuster_b")
        page.goto(web_url + "/claims/CL-30877?tab=payee")
        expect(page.get_by_test_id("payee-verify")).to_be_visible()
        # The claim's next step is the change, not the payout it voided.
        expect(page.get_by_test_id("waiting-on")).to_contain_text("Payee change v2")
        expect(page.get_by_test_id("waiting-on")).to_contain_text("your turn")
        expect(page.locator('[data-testid="payee-steps"] [aria-current="step"]')).to_have_text(
            "Verify by call-back"
        )
        shot(page, "payee-verify-step")

        # A party (the garage) sees its own view, on the documents shared with it.
        act_as(page, "garage_partner")
        page.goto(web_url + "/claims")
        page.get_by_test_id("claims").get_by_role("link").first.click()
        expect(page.get_by_test_id("party-view")).to_be_visible()
        expect(page.locator("#tab-coverage")).to_have_attribute("aria-selected", "true")
        shot(page, "party-view")

        # Oversight in Japanese.
        act_as(page, "claims_manager")
        page.goto(web_url + "/monitoring")
        page.get_by_role("button", name="日本語").click()
        expect(page.locator("h1")).to_have_text("監視")
        shot(page, "oversight-ja")

        browser.close()
    assert not errors, f"browser console errors (a CSP violation is one): {errors}"
