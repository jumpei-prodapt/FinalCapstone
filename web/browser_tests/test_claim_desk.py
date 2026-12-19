"""Exercise the Japanese handoff on the isolated browser-test seed, without a model key."""

import os

import pytest
from playwright.sync_api import expect, sync_playwright

from scripts.demo.env import ROOT
from web.browser_tests.test_q1_walk import no_clear_values
from web.browser_tests.test_q1_walk import web_url as web_url


@pytest.mark.timeout(600)
def test_claim_desk(web_url: str) -> None:
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel=os.getenv("PLAYWRIGHT_CHANNEL", "chrome") or None)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(error.name))

        def capture(name: str) -> None:
            no_clear_values(page)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if os.getenv("WEB_EVIDENCE") == "1":
                folder = ROOT / "data" / "claim-desk"
                folder.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=folder / f"{name}.png")

        page.goto(web_url + "/")
        page.select_option("#username", "adjuster_a")
        page.locator('[data-testid="identity-form"] button').click()
        page.get_by_role("button", name="日本語").click()
        expect(page.locator(".who small")).to_have_text("査定担当")
        page.get_by_test_id("worklist").get_by_role("link", name="CL-30418").click()
        expect(page.get_by_test_id("chosen")).to_contain_text("CL-30418")
        capture("01-queue")
        page.get_by_test_id("chosen").get_by_role("link", name="査定画面を開く").click()
        # The demo seed stores extraction, coverage and damage from recorded model replies
        # (ADR-179), so three of the four checks are completed and each carries the badge;
        # the fraud check has not run yet and carries none.
        expect(page.get_by_test_id("completed-checks")).to_have_text("3 / 4")
        checks = page.get_by_test_id("checklist").locator("li")
        expect(checks).to_have_count(4)
        for recorded in range(3):
            expect(checks.nth(recorded).get_by_test_id("recorded-reply")).to_have_text(
                "録音した応答"
            )
        expect(checks.nth(3).get_by_test_id("recorded-reply")).to_have_count(0)
        expect(page.get_by_test_id("waiting-on")).to_contain_text("未完了の項目を確認してください")
        capture("02-assessment")
        page.set_viewport_size({"width": 390, "height": 844})
        capture("03-mobile")
        page.set_viewport_size({"width": 1440, "height": 900})

        page.get_by_test_id("checklist").get_by_role("link", name="不正の兆候を確認").click()
        page.get_by_role("button", name="この案件をチェック").click()
        expect(page.locator('[data-code="done"]')).to_be_visible()
        page.get_by_role("link", name="保存済みの結果で再計算する画面へ").click()
        page.get_by_role("button", name="推奨と支払備金を再計算").click()
        # With the fraud check run, all four checks are completed (ADR-179 seed). Coverage stays
        # unclear, so the claim waits on a review of the reasons before any payout.
        expect(page.get_by_test_id("completed-checks")).to_have_text("4 / 4")
        expect(page.get_by_test_id("waiting-on")).to_have_count(1)
        expect(page.get_by_test_id("waiting-on")).to_contain_text(
            "支払申請の前に通常審査の理由を確認してください"
        )

        page.get_by_role("tab", name="支払", exact=True).click()
        form = page.get_by_test_id("propose-form")
        expect(form).to_be_visible()
        expect(page.locator('.tab.on[aria-selected="true"]')).to_have_text("支払")
        expect(form.locator('[name="amount"]')).to_have_value("")
        expect(page.get_by_test_id("payee-request")).not_to_be_visible()
        page.evaluate("window.scrollTo(0, 0)")
        capture("04-payout")
        form.locator('[name="amount"]').fill("420000")
        form.locator('[name="reason"]').fill("Garage estimate")
        form.locator('[name="policy_clause"]').fill("OD-2.1")
        form.locator("button").click()
        expect(
            page.locator('#proposal-feedback [data-code="excess_reason_required"]')
        ).to_be_visible()
        expect(form.locator('[name="amount"]')).to_have_value("420000")
        expect(form.locator('[name="reason"]')).to_have_value("Garage estimate")
        form.locator('[name="amount"]').fill("150000")
        form.locator("button").click()
        expect(
            page.get_by_test_id("waiting-on").locator('a[href^="/approvals?p="]')
        ).to_be_visible()
        expect(page.get_by_test_id("waiting-on")).not_to_contain_text("あなたの担当")
        expect(page.get_by_test_id("payout")).to_have_count(1)
        page.locator("details.menu > summary").click()
        page.select_option("#username", "adjuster_b")
        page.locator('[data-testid="identity-form"] button').click()
        page.get_by_test_id("waiting-on").locator('a[href^="/approvals?p="]').click()
        expect(page.get_by_test_id("for-you")).to_contain_text("CL-30418")
        expect(page.get_by_test_id("compare")).to_contain_text("₹1,80,000.00")
        capture("05-approval")
        page.locator("form.decision button").click()
        expect(page.get_by_test_id("decision").locator(".p-approved")).to_be_visible()
        expect(page.get_by_test_id("for-you")).not_to_contain_text("CL-30418")
        assert not errors
        browser.close()
