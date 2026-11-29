"""Two real cookie sessions, including a dropped response after the SQLite commit."""

import os
from time import sleep, time
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from tests.identity_support import PASSWORD
from tests.starline_local_demo import native, register


def millis():
    return round(time() * 1000)


def watch_ready(page):
    page.evaluate("""() => {
      window.readyTime = null;
      const observer = new MutationObserver(() => {
        if ([...document.querySelectorAll('h2')].some(h => h.textContent === '双方已就位')) {
          window.readyTime = Date.now(); observer.disconnect()
        }
      });
      observer.observe(document.body, {subtree:true, childList:true, characterData:true})
    }""")


def exercise(ui, console, _restart):
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
        a = browser.new_context().new_page()
        register(a, ui, "等待端", console)
        enrollment = browser.new_context()
        email = register(enrollment.new_page(), ui, "加入端", console)
        enrollment.close()
        b = browser.new_context().new_page()
        for lost in (False, True):
            a.goto(ui + "/pairs")
            a.locator('[data-test="create-pair"]').click()
            link = a.locator("#invite-link").input_value()
            room = a.url
            watch_ready(a)
            auth_times = []

            def authenticated(response):
                if (
                    urlsplit(response.url).path in {"/api/me", "/api/sessions"}
                    and response.status == 200
                ):
                    auth_times.append(millis())

            b.on("response", authenticated)
            opened = millis()
            b.goto(link)
            if not lost:
                b.locator("#email").fill(email)
                b.locator("#password").fill(PASSWORD)
                b.get_by_role("button", name="登录", exact=True).click()
            else:
                b.get_by_role("link", name="进入我的房间").click()
            button = b.locator('[data-test="join-pair"]')
            expect(button).to_be_visible()
            expect(b.get_by_role("region", name="已加入房间")).to_be_visible()
            verified = millis()
            b.remove_listener("response", authenticated)
            assert auth_times
            watch_ready(b)
            times = {}
            reads = []
            posts = []

            def request(req):
                path = urlsplit(req.url).path
                if path == "/api/pairs/join" and req.method == "POST":
                    posts.append(millis())
                if path == "/api/pairs" and req.method == "GET":
                    reads.append("x-pair-invite" in req.headers)

            def response(res):
                if res.url.endswith("/api/pairs/join") and res.request.method == "POST":
                    times["accepted"] = millis()

            def drop(route):
                result = route.fetch()
                assert result.status == 200
                times["accepted"] = millis()
                sleep(0.35)
                route.abort("failed")

            b.on("request", request)
            b.on("response", response)
            if lost:
                b.route("**/api/pairs/join", drop)
                button.evaluate("el => {el.click(); el.click()}")
            else:
                button.click()
            expect(b.get_by_role("heading", name="双方已就位")).to_be_visible()
            expect(a.get_by_role("heading", name="双方已就位")).to_be_visible(
                timeout=8000
            )
            assert b.url == room and len(posts) == 1
            assert reads == ([True] if lost else [])
            print(
                "lost=",
                lost,
                "ms from invite open: open=0 auth response=",
                auth_times[-1] - opened,
                "join button ready=",
                verified - opened,
                "join start=",
                posts[0] - opened,
                "server response=",
                times["accepted"] - opened,
                "B room=",
                b.evaluate("window.readyTime") - opened,
                "A ready=",
                a.evaluate("window.readyTime") - opened,
            )
            b.remove_listener("request", request)
            b.remove_listener("response", response)
            b.reload()
            expect(b.get_by_role("heading", name="双方已就位")).to_be_visible()
            for page in (a, b):
                page.get_by_role("link", name="进入剧本书架").click()
                expect(page).to_have_url(room + "/library")
        browser.close()


if __name__ == "__main__":
    native(exercise)
