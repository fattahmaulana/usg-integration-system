"""Staff page (/app): create an order, work the verification queue, switch language, no script injection."""

import generate
import requests
from conftest import ADMIN, BASE, SYNTH
from playwright.sync_api import Dialog, sync_playwright

XSS_NAME = '<img src=x onerror="alert(1)">'


def test_staff_page_order_and_queue(admin: requests.Session) -> None:
    dialogs: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_context(ignore_https_errors=True, viewport={"width": 1366, "height": 900}).new_page()

        def on_dialog(d: Dialog) -> None:
            dialogs.append(d.message)
            d.dismiss()

        page.on("dialog", on_dialog)
        page.goto(f"{BASE}/app")
        page.wait_for_url(lambda url: "/login" in url)
        page.fill("#u", ADMIN[0])
        page.fill("#p", ADMIN[1])
        page.click("button")
        page.wait_for_url(f"{BASE}/app")
        page.locator("#h-queue", has_text="Antrean verifikasi").wait_for()

        # New order for the patient of the phase 1 study, which waits in the queue without an order.
        form = page.locator("#new")
        form.locator("[name=mrn]").fill("SYN00001")
        form.locator("[name=name]").fill(XSS_NAME)
        form.locator("[name=procedure_description]").fill("US ABDOMEN")
        form.locator("[name=scheduled_at]").fill("2026-01-01T10:00")
        form.locator("[name=accession_number]").fill("UI00001")
        form.locator("button").click()
        page.get_by_text("Tersimpan. UI00001").wait_for()
        page.locator("#orders").get_by_text(XSS_NAME).wait_for()  # shown as text, not executed

        row = page.locator("#queue tr", has_text="SYN00001")
        row.locator("input").fill("UI00001")
        row.locator("button").click()
        page.locator("#queue-msg", has_text="Tersimpan").wait_for()
        page.screenshot(path=str(SYNTH.parent / "staff-page-id.png"), full_page=True)

        page.locator("#lang").click()
        page.locator("#h-queue", has_text="Verification queue").wait_for()
        page.screenshot(path=str(SYNTH.parent / "staff-page-en.png"), full_page=True)
        browser.close()

    assert dialogs == [], f"script ran from patient data: {dialogs}"
    uid = generate.uid("study", "1")
    studies = admin.get(f"{BASE}/api/studies", params={"limit": 1000}, timeout=30).json()
    linked = next(s for s in studies if s["study_instance_uid"] == uid)
    assert (linked["link_status"], linked["accession_number"]) == ("manual", "UI00001")
    assert admin.get(f"{BASE}/api/orders/UI00001", timeout=30).json()["status"] == "images_received"
