"""Check R4.1 scene plates on the real game route.

LAYOUT_BASE_URL defaults to http://127.0.0.1:5207.
The candidate server must be started with VITE_SCENE_CANDIDATES=1.
`--release` expects a server started without that flag. Production files are
audited separately from frontend/dist.

These pages use HTTP/WS fixtures. They are not a two-player backend acceptance.
"""

import json
import os
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(
    os.environ.get(
        "SCENE_CANDIDATE_SCREENSHOTS",
        ROOT / "docs/reports/t17-3-6-6-r4/screenshots",
    )
)
FILES = {
    ("starline", "a"): "starline-a-platform",
    ("starline", "b"): "starline-b-cab",
    ("lighthouse", "a"): "lighthouse-a-tower",
    ("lighthouse", "b"): "lighthouse-b-observatory",
}


def fulfill(body):
    def handle(route, _request=None):
        route.fulfill(json=body)

    return handle


def open_save(page, base, script, role, scene, version="1.2.0", query="", broken=False):
    page.goto(base)
    fixture = page.evaluate("""async () => ({
        me: (await import('/tests/fixtures.ts')).me,
        save: (await import('/tests/resource-fixtures.ts')).snapshot
    })""")
    save = fixture["save"]
    save.update(
        role=role,
        script_id=script,
        script_version=version,
        scene_id=scene,
    )
    save["personal"]["devices"] = {"echo_gate": {}}
    page.route("**/api/me", fulfill(fixture["me"]))
    page.route("**/api/saves/save_one", fulfill(save))
    page.route_web_socket(
        "**/api/ws/saves/*",
        lambda ws: ws.send(json.dumps({"type": "snapshot", "save": save})),
    )
    if broken:
        page.route(
            "**/*starline-a-platform*",
            lambda route: route.fulfill(status=404, body="missing"),
        )
    pngs = []
    page.on(
        "response",
        lambda response: pngs.append(response.url) if ".png" in response.url else None,
    )
    page.goto(base + "/saves/save_one" + query)
    return pngs


def assert_decoded(page, script, role, pngs):
    plate = page.locator(".scene-candidate")
    expect(plate).to_be_visible()
    expect(plate).to_have_attribute("data-review", "production_candidate")
    expect(page.get_by_text("尚未签核")).to_be_visible()
    decoded = page.evaluate("""async () => {
        const img = document.querySelector('.scene-candidate')
        await img.decode()
        return {complete: img.complete, width: img.naturalWidth, height: img.naturalHeight}
    }""")
    assert decoded == {"complete": True, "width": 1280, "height": 720}
    own = FILES[(script, role)]
    assert any(own in url for url in pngs)
    assert not any(
        name in url
        for url in pngs
        for pair, name in FILES.items()
        if pair != (script, role)
    )
    expect(page.locator(".scene-stage svg")).to_be_visible()


def assert_absent(page, pngs):
    expect(page.locator(".scene-candidate")).to_have_count(0)
    expect(page.locator(".scene-stage svg")).to_be_visible()
    assert not any(name in url for name in FILES.values() for url in pngs)


def run(mode):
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
        launch = {"headless": True}
        chromium = os.environ.get("CHROMIUM_PATH")
        if chromium:
            launch["executable_path"] = chromium
        browser = playwright.chromium.launch(**launch)
        if mode == "release":
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            pngs = open_save(
                page, base, "starline", "a", "survey", query="?candidates=1"
            )
            assert_absent(page, pngs)
            browser.close()
            print("Unset candidate flag ignored the candidate query")
            return
        for script, role, scene in shots:
            for name, width, height in frames:
                page = browser.new_page(
                    viewport={"width": width, "height": height},
                    reduced_motion="reduce",
                )
                pngs = open_save(page, base, script, role, scene)
                assert_decoded(page, script, role, pngs)
                page.locator(".scene-stage").screenshot(
                    path=OUT / f"{script}-{role}-{name}.png"
                )
                page.close()
        legacy = browser.new_page(viewport={"width": 1280, "height": 800})
        legacy_pngs = open_save(
            legacy, base, "starline", "a", "survey", version="1.0.0"
        )
        assert_absent(legacy, legacy_pngs)
        legacy.close()
        failed = browser.new_page(viewport={"width": 1280, "height": 800})
        open_save(failed, base, "starline", "a", "survey", broken=True)
        expect(failed.locator(".scene-candidate")).to_have_count(0)
        expect(failed.locator(".scene-stage svg")).to_be_visible()
        expect(failed.get_by_role("button", name="回声闸")).to_be_visible()
        failed.close()
        browser.close()
    print(f"Candidate plates decoded; screenshots are in {OUT}")


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "candidates")
