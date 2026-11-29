"""Exercise the real game route and WebGL using explicit HTTP/WS snapshot fixtures."""

import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def run():
    base = os.environ.get("LAYOUT_BASE_URL", "http://127.0.0.1:5199")
    out = Path(__file__).resolve().parents[1] / "test-results" / "starline-3d"
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="msedge",
            args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
        )
        for role, device in (("a", "echo_gate"), ("b", "power_panel")):
            page = browser.new_page(reduced_motion="reduce")
            page.goto(base)
            fixture = page.evaluate("""async () => ({
                me: (await import('/tests/fixtures.ts')).me,
                save: (await import('/tests/resource-fixtures.ts')).snapshot
            })""")
            save = fixture["save"]
            save.update(
                role=role,
                script_id="starline",
                script_version="1.2.0",
                scene_id="survey",
            )
            save["personal"]["devices"] = {device: {}}
            page.route("**/api/me", lambda route: route.fulfill(json=fixture["me"]))
            page.route("**/api/saves/save_one", lambda route: route.fulfill(json=save))
            page.route_web_socket(
                "**/api/ws/saves/*",
                lambda ws: ws.send(json.dumps({"type": "snapshot", "save": save})),
            )
            url = base + "/saves/save_one"
            page.goto(url)
            expect(page.locator("#game-scene")).to_be_visible()
            expect(page.locator("canvas")).to_have_count(0)
            page.goto(url + "?preview=3d")
            canvas = page.locator("canvas")
            expect(canvas).to_be_visible()
            assert canvas.evaluate(
                "c => c.getContext('webgl2') !== null && c.width > 0"
            )
            canvas.screenshot(path=out / f"station-{role}.png")
            page.get_by_role(
                "button", name="查看回声闸" if role == "a" else "查看能源面板"
            ).click()
            expect(page.locator("#device-" + device)).to_be_focused()
            page.get_by_role("button", name="播放轨道镜头样片").click()
            page.wait_for_function("document.querySelector('video').currentTime > 0")
            page.get_by_role("button", name="跳过样片").click()
            expect(page.locator("video")).to_be_hidden()
            save.update(scene_id="boarding", version=8)
            save["presentation"]["visual_state"] = [
                {"id": "rail_connected", "value": True}
            ]
            page.reload()
            expect(page.locator('[data-test="save-entry"]')).to_contain_text("boarding")
            expect(canvas).to_be_visible()
            canvas.evaluate(
                "c => c.getContext('webgl2').getExtension('WEBGL_lose_context').loseContext()"
            )
            page.get_by_role("button", name="重试三维画面").click()
            expect(canvas).to_be_visible()
            expect(page.locator("#game-scene")).to_be_visible()
            page.close()
        print(
            "Passed: Edge",
            browser.version,
            "WebGL2, both roles, hotspot, clip, reload, context recovery",
        )
        browser.close()


if __name__ == "__main__":
    run()
