"""Rehearse payouts, investigation hold and the offline licence upload in Chrome."""

import os
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect, sync_playwright

from web.browser_tests.test_q1_walk import STATE, no_clear_values
from web.browser_tests.test_q1_walk import web_url as web_url


def sign_in(page: Page, user: str) -> None:
    if not page.locator("#username").is_visible():
        page.locator("details.menu > summary").click()
    page.select_option("#username", user)
    page.get_by_test_id("identity-form").locator("button").click()


def assess(page: Page, url: str, expected: str) -> None:
    page.goto(url + "?tab=investigation")
    page.locator("#fraud-check button").click()
    expect(page.locator('[data-code="done"]').first).to_be_visible()
    warning = page.get_by_test_id("fraud-warning")
    if expected == "refer_to_investigation":
        expect(warning).to_contain_text("Investigation not started")
        for value in ("₹1,44,000.00", "₹72,000.00", "+100%"):
            expect(warning).to_contain_text(value)
    else:
        expect(warning).to_have_count(0)
    page.get_by_test_id("apply-check").locator("button").click()
    expect(page.get_by_test_id("completed-checks")).to_have_text("4 / 4")
    expect(page.get_by_test_id("recommendation")).to_have_text(expected)
    no_clear_values(page)


def licence(page: Page, base: str, directory: Path, *, live: bool) -> None:
    url = base + "/claims/CL-60104"
    assess(page, url, "standard_review")
    expect(page.locator("#sec-assessment")).to_contain_text("coverage_unclear")
    page.goto(url + "?tab=coverage")
    expect(page.get_by_test_id("coverage-results")).to_contain_text("driving_licence")
    form = page.get_by_test_id("supplement")
    form.locator("input[type=file]").set_input_files(directory / "CL-60104-licence.pdf")
    form.locator("button").click()
    if live:
        expect(page.get_by_test_id("recommendation")).to_have_text("fast_track", timeout=120000)
    else:
        expect(page.locator('[data-code="llm_unavailable"]').first).to_be_visible()
        expect(page.get_by_test_id("updated-route")).to_have_text("standard_review")
    page.goto(url + "?tab=coverage")
    expect(page.get_by_test_id("documents").locator("tbody tr")).to_have_count(3)
    no_clear_values(page)


def payout(page: Page, base: str, investigation: bool) -> None:
    url = base + ("/claims/CL-60103" if investigation else "/claims/CL-60101")
    assess(page, url, "refer_to_investigation" if investigation else "fast_track")
    if investigation:
        expect(page.get_by_test_id("fraud-state")).to_have_text("Investigation needed")
        page.goto(url + "?tab=investigation")
        signal = page.get_by_test_id("claim-signals").locator("tbody td").last.inner_text()
        sign_in(page, "investigator")
        page.goto(url + "?tab=investigation")
        case = page.get_by_test_id("open-case")
        case.locator("select").select_option("inflated_estimate")
        case.locator("input[name=signal_id]").fill(signal)
        case.locator("button").click()
        expect(page.get_by_test_id("cases")).to_contain_text("inflated_estimate")
        expect(page.get_by_test_id("fraud-warning")).to_contain_text("Under investigation")
        sign_in(page, "adjuster_a")
    page.goto(url + "?tab=payments")
    form = page.get_by_test_id("propose-form")
    if not form.is_visible():
        page.locator("details.proposal summary").click()
    form.locator("[name=amount]").fill("71000" if investigation else "26750")
    form.locator("[name=reason]").fill("Garage estimate")
    form.locator("[name=policy_clause]").fill("OD-2.1")
    form.locator("button").click()
    expect(page.get_by_test_id("payout")).to_be_visible()
    sign_in(page, "adjuster_b")
    page.goto(url + "?tab=payments")
    page.locator(".manual-payment summary").click()
    page.locator('form[action$="/approve"] button').first.click()
    expect(page.locator(".p-approved").first).to_be_visible()
    payment = page.get_by_test_id("payout").locator("p.note.mono").inner_text().split()[-1]
    sign_in(page, "settlement_service")
    page.goto(base + "/approvals")
    expect(page.locator("h1")).to_have_text("Payment execution")
    expect(page.locator("body")).not_to_contain_text("No payout is waiting.")
    expect(page.locator("body")).not_to_contain_text("There is no screen here for this user.")
    execute = page.get_by_test_id("execute-form")
    if not execute.is_visible():
        page.locator("details:has([data-testid=execute-form]) summary").click()
    execute.locator("input[name=payment_id]").fill(payment)
    execute.locator("button").click()
    if investigation:
        expect(page.locator('#execute-result [data-code="open_investigation"]')).to_be_visible()
    else:
        expect(page.locator("#execute-result strong")).to_have_text("paid")
    no_clear_values(page)


@pytest.mark.timeout(600)
def test_flow(web_url: str) -> None:
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel=os.getenv("PLAYWRIGHT_CHANNEL", "chrome") or None)
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.goto(web_url)
        sign_in(page, "adjuster_a")
        licence(page, web_url, STATE, live=False)
        payout(page, web_url, False)
        sign_in(page, "adjuster_a")
        payout(page, web_url, True)
        browser.close()
