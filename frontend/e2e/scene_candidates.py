"""Photograph the R4.1 scene plates on the real game route.

Requires the Vite dev server in LAYOUT_BASE_URL (default http://127.0.0.1:5207).
Uses the same HTTP/WS fixtures as the 3D route test. Screenshots are runtime
views, not the offline generator frames.
"""

import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/reports/t17-3-6-6-r4/screenshots"


def fulfill(body):
    def handle(route, _request=None):
        route.fulfill(json=body)

    return handle


def open_save(page, base, script, role, scene):
    page.goto(base)
    fixture = page.evaluate("""async () => ({
        me: (await import('/tests/fixtures.ts')).me,
        save: (await import('/tests/resource-fixtures.ts')).snapshot
    })""")
    save = fixture["save"]
    save.update(role=role, script_id=script, script_version="1.2.0", scene_id=scene)
    page.route("**/api/me", fulfill(fixture["me"]))
    page.route("**/api/saves/save_one", fulfill(save))
    page.route_web_socket(
        "**/api/ws/saves/*",
        lambda ws: ws.send(json.dumps({"type": "snapshot", "save": save})),
    )
    page.goto(base + "/saves/save_one")
    plate = page.locator(".scene-candidate")
    expect(plate).to_be_visible()
    expect(plate).to_have_attribute("data-review", "production_candidate")
    expect(page.locator(".scene-stage svg")).to_be_visible()
    return plate


def run():
    base = os.environ.get("LAYOUT_BASE_URL", "http://127.0.0.1:5207")
    OUT.mkdir(parents=True, exist_ok=True)
    shots = (
        ("starline", "a", "survey"),
        ("starline", "b", "survey"),
        ("lighthouse", "a", "calibration"),
        ("lighthouse", "b", "calibration"),
    )
    frames = (("landscape", 1280, 800), ("portrait", 390, 844))
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_PATH"),
            headless=True,
        )
        for script, role, scene in shots:
            for name, width, height in frames:
                page = browser.new_page(
                    viewport={"width": width, "height": height},
                    reduced_motion="reduce",
                )
                open_save(page, base, script, role, scene)
                page.locator(".scene-stage").screenshot(
                    path=OUT / f"{script}-{role}-{name}.png"
                )
                page.close()
        browser.close()
    print(f"Wrote scene screenshots to {OUT}")


if __name__ == "__main__":
    run()
