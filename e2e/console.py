"""Use the council console and the offline crash form as people do, in a real browser.

    python -m e2e.console        # needs playwright and Chrome; starts its own server
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import expect, sync_playwright

SITE = "http://localhost:8799"
API = f"{SITE}/api/v1/authorities/kampala"
PASSWORD = "a test phrase for this run"  # noqa: S105


def first_code() -> str:
    """An enrolled council, and the one-time code of its first person."""
    from sqlalchemy import select

    from backend.app.database import session_factory
    from backend.app.models import Authority
    from backend.app.security import issue_key

    with session_factory()() as db:
        council = db.scalar(select(Authority).where(Authority.slug == "kampala"))
        council.enrolled = True
        key = issue_key(db, authority_id=council.id, label="first key", role="admin")[1]
        db.commit()
    request = urllib.request.Request(  # noqa: S310
        f"{API}/users", json.dumps({"username": "kc-001", "role": "admin"}).encode(),
        {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    code = json.load(urllib.request.urlopen(request))["code"]  # noqa: S310
    danger = urllib.request.Request(  # noqa: S310
        f"{SITE}/api/v1/public/areas/kampala/hazards",
        json.dumps({"category": "pothole", "lat": 0.315, "lon": 32.58}).encode(), {"Content-Type": "application/json"})
    urllib.request.urlopen(danger)  # noqa: S310
    return code


def run(page, code: str) -> None:
    problems: list[str] = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("response", lambda r: r.status >= 500 and problems.append(f"{r.status} {r.url}"))
    message, sign_in = page.locator("#msg"), page.get_by_role("button", name="Sign in", exact=True)

    # First time: the code, and a password of their own.
    page.goto(f"{SITE}/console.html")
    page.get_by_role("button", name="First time").click()
    page.get_by_label("Council", exact=True).fill("kampala")
    page.get_by_label("Username").fill("kc-001")
    page.get_by_label("One-time code").fill(code.lower())
    page.get_by_label("Choose a password").fill(PASSWORD)
    sign_in.click()

    # An admin adds someone, changes their role, and cannot change their own.
    page.get_by_role("button", name="Admin").click()
    page.locator("#newuser").get_by_label("Username").fill("kc-002")
    page.get_by_role("button", name="Add person").click()
    expect(page.locator("#coded")).to_contain_text("Give this code to kc-002")
    page.get_by_label("Role of kc-002").select_option("editor")
    expect(message).to_contain_text("Role changed")
    page.get_by_label("Role of kc-001").select_option("viewer")
    expect(message).to_contain_text("cannot change your own access")
    expect(page.get_by_label("Role of kc-001")).to_have_value("admin")

    # A public report shows on its tab until someone deals with it.
    reports = page.locator('[data-tab="Reports"]')
    expect(reports).to_have_text("Reports1")
    reports.click()
    expect(page.get_by_role("heading", name="1 public report waiting")).to_be_visible()
    page.get_by_role("button", name="Resolve").click()
    expect(page.locator("#view")).to_contain_text("Everything has been dealt with")
    expect(reports).to_have_text("Reports")

    # Signing out leaves nothing behind for the next person at this computer.
    page.get_by_role("button", name="Sign out").click()
    expect(page.locator("#view")).to_be_empty()
    expect(page.get_by_label("Username")).to_have_value("")
    page.get_by_label("Username").fill("kc-001")
    page.get_by_label("Password").fill("not the password")
    sign_in.click()
    expect(message).to_contain_text("password is wrong")
    page.get_by_label("Password").fill(PASSWORD)
    sign_in.click()
    expect(page.get_by_role("button", name="Sign out")).to_be_visible()
    page.get_by_role("button", name="Sign out").click()

    # An officer saves a crash with no connection, then sends it.
    page.goto(f"{SITE}/record.html")
    page.context.set_offline(True)
    page.get_by_label("Latitude").fill("0.31")
    page.get_by_label("Longitude").fill("32.58")
    page.get_by_role("button", name="Save on this device").click()
    expect(page.locator("#waiting")).to_have_text("1 waiting to be sent")
    page.get_by_label("Council").fill("kampala")
    page.get_by_label("Username").fill("kc-001")
    page.get_by_label("Password").fill(PASSWORD)
    send = page.get_by_role("button", name="Send to the council")
    send.click()
    expect(page.locator("#result")).to_contain_text("still saved here")
    page.context.set_offline(False)
    send.click()
    expect(page.locator("#result")).to_contain_text("1 sent")
    expect(page.locator("#waiting")).to_have_text("Nothing waiting to be sent")

    if problems:
        raise RuntimeError(f"the page reported problems: {problems}")


if __name__ == "__main__":
    os.environ.update(TS_DATABASE_URL=f"sqlite:///{tempfile.mkdtemp()}/e2e.db", TS_BACKGROUND_SYNC="false",
                      TS_ENVIRONMENT="development")
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.app.main:app",  # noqa: S603
                               "--port", "8799", "--log-level", "warning"])
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"{SITE}/api/v1/health")  # noqa: S310
                break
            except OSError:
                time.sleep(0.5)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome")
            page = browser.new_page()
            try:
                run(page, first_code())
            except Exception:
                page.screenshot(path="failure.png", full_page=True)
                raise
            finally:
                browser.close()
        print("the console and the crash form work in a browser")
    finally:
        server.terminate()
