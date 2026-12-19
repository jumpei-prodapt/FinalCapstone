"""Use only the isolated demo. No provider key or unmasking needed to inspect a photo."""

import os

import pytest
from playwright.sync_api import expect, sync_playwright

from scripts.demo.env import ROOT
from web.browser_tests.test_q1_walk import no_clear_values
from web.browser_tests.test_q1_walk import web_url as web_url


@pytest.mark.timeout(600)
def test_evidence_and_ops(web_url: str) -> None:
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel=os.getenv("PLAYWRIGHT_CHANNEL", "chrome") or None)
        page = browser.new_page(viewport={"width": 1440, "height": 925})
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(error.name))
        posts: list[str] = []
        page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)

        def capture(name: str) -> None:
            no_clear_values(page)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if os.getenv("WEB_EVIDENCE") == "1":
                folder = ROOT / "data" / "evidence-ops"
                folder.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=folder / f"{name}.png")

        page.goto(web_url)
        page.select_option("#username", "adjuster_a")
        page.get_by_test_id("identity-form").locator("button").click()
        page.get_by_role("button", name="日本語").click()
        page.goto(web_url + "/claims/CL-30418?tab=assessment")
        page.locator("#tab-coverage").click()
        expect(page.get_by_test_id("documents")).to_be_visible()
        expect(page.locator("#tab-coverage.on")).to_be_visible()
        expect(page.get_by_test_id("view-photos").locator("img")).to_have_js_property(
            "complete", True
        )
        capture("04-documents")
        posts.clear()
        page.get_by_test_id("view-photos").click()
        expect(page.get_by_test_id("documents")).to_be_hidden()
        viewer = page.get_by_test_id("photo-viewer")
        expect(viewer).to_be_visible()
        expect(viewer.locator("[data-slide]")).to_have_count(3)
        page.wait_for_load_state("networkidle")
        capture("05-photos")
        viewer.get_by_role("radio", name="写真 2", exact=True).check()
        page.keyboard.press("ArrowRight")
        expect(viewer.locator("[data-slide]:visible")).to_have_attribute("data-slide", "3")
        page.keyboard.press("ArrowLeft")
        expect(viewer.locator("[data-slide]:visible")).to_have_attribute("data-slide", "2")
        viewer.get_by_role("button", name="写真を拡大").click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_be_visible()
        image = dialog.get_by_role("img")
        expect(image).to_have_attribute("alt", "写真 2")
        dialog.get_by_text("2倍に拡大", exact=True).click()
        expect(dialog.get_by_text("全体を表示", exact=True)).to_be_visible()
        assert image.evaluate(
            "el => Math.abs(el.offsetWidth - 2*el.parentElement.clientWidth) <= 1"
        )
        dialog.get_by_role("button", name="次の写真").click()
        expect(image).to_have_attribute("alt", "写真 3")
        expect(image).to_have_js_property("complete", True)
        capture("06-enlarged")
        dialog.get_by_role("button", name="前の写真").click()
        expect(image).to_have_attribute("alt", "写真 2")
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        assert not posts
        page.get_by_test_id("analyse-photos").click()
        # Pattern B (ADR-179): the real model's recorded reply, badged, never a live call.
        expect(page.locator("#damage-result").get_by_test_id("recorded-reply")).to_be_visible()
        expect(page.get_by_test_id("photo-viewer")).to_be_visible()
        expect(viewer.locator("[data-slide]:visible")).to_have_attribute("data-slide", "2")
        expect(page.get_by_test_id("estimate-comparison")).to_have_count(1)
        capture("07-recorded")
        page.get_by_test_id("view-documents").click()
        page.get_by_test_id("documents").get_by_role("link", name="本文を読む").first.click()
        expect(page.get_by_test_id("document-open")).to_be_visible()
        page.get_by_test_id("view-photos").click()
        expect(page.locator("#damage-result").get_by_test_id("recorded-reply")).to_be_visible()
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(web_url + "/claims/CL-30418?tab=coverage#sec-photos")
        expect(page.locator("#sec-photos")).to_be_in_viewport()
        page.wait_for_load_state("networkidle")
        capture("08-mobile-photos")
        viewer.get_by_role("button", name="写真を拡大").click()
        expect(image).to_have_attribute("alt", "写真 1")
        dialog.get_by_role("button", name="前の写真").click()
        expect(image).to_have_attribute("alt", "写真 3")
        dialog.get_by_role("button", name="閉じる").click()
        expect(dialog).to_be_hidden()
        page.locator("details.menu > summary").click()
        page.select_option("#username", "ai_ops")
        page.get_by_test_id("identity-form").locator("button").click()
        page.get_by_role("link", name="AI監視を開く").click()
        expect(page.get_by_test_id("monitoring-summary")).to_be_visible()
        # Pattern B answers the damage run from the recording (ADR-179): not a hold.
        expect(page.get_by_test_id("ops-holds")).to_be_visible()
        capture("09-mobile-ops")
        page.set_viewport_size({"width": 1440, "height": 925})
        page.get_by_role("link", name="直近 7 日間").click()
        expect(page).to_have_url(web_url + "/monitoring?hours=168")
        capture("10-ops")
        assert not errors
        browser.close()
