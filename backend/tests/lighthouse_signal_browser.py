"""Run an isolated dual-browser L03 smoke with synthetic release media.

From backend: uv run --locked python -m tests.lighthouse_signal_browser
Set CHROMIUM_PATH to use a system Chromium instead of Playwright's installation.
"""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

import httpx
from playwright.sync_api import expect, sync_playwright

from tests.browser_media_sample import MediaSample, PROFILES
from tests.contracts.support import Platform
from tests.identity_support import ORIGIN, unique_email
from tests.restart_support import config, register, server, until


def ready(url):
    try:
        return httpx.get(url, timeout=1, trust_env=False).is_success
    except (httpx.ConnectError, httpx.TimeoutException):
        return False


def main():
    serve(play, "1.1.0")
    print(
        "L03 dual Chromium: two sessions, UI contrast, wrong reply, retry, verify, lock and reload passed"
    )


def serve(scenario, version, *, story="lighthouse", mongo=None):
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    ui = f"http://127.0.0.1:{port}"
    with TemporaryDirectory(prefix="twoworlds-rule-browser-") as directory:
        root = Path(directory)
        env, api = config(
            root,
            "mongo" if mongo else "sqlite",
            mongo,
            origin=f"{ORIGIN},{ui}",
            signal_content=story == "lighthouse" and version == "1.1.0",
            tide_content=story == "lighthouse" and version == "1.2.0",
            starline_echo_content=story == "starline" and version == "1.1.0",
            starline_survey_content=story == "starline" and version == "1.2.0",
        )
        with (
            server(root, env, api),
            (root / "vite.log").open("wb") as log,
            subprocess.Popen(
                [
                    "node",
                    "node_modules/vite/bin/vite.js",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--strictPort",
                ],
                cwd=frontend,
                env=os.environ | {"VITE_API_BASE_URL": api},
                stdout=log,
                stderr=subprocess.STDOUT,
            ) as vite,
        ):
            try:
                until(lambda: ready(ui))
                scenario(root, api, ui)
            finally:
                vite.terminate()


@contextmanager
def game_pages(
    root,
    api,
    ui,
    version,
    *,
    mobile=False,
    story="lighthouse",
    preview=False,
    init_script=None,
):
    with httpx.Client(base_url=api, trust_env=False) as http:
        game = Platform(http, lambda: None)
        a = register(http, root, unique_email(), "守灯人")
        b = register(http, root, unique_email(), "观测者")
        _, _, pair = game.pair(a=a, b=b)
        save = game.save(a, pair, script=story, version=version)

    with sync_playwright() as playwright:
        executable = os.environ.get("CHROMIUM_PATH")
        browser = playwright.chromium.launch(
            executable_path=executable,
            channel="chromium" if preview and not executable else None,
            args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
            if preview
            else [],
        )
        pages = []
        samples = []
        unsafe_messages = []
        declaration = (
            Path(__file__).resolve().parents[1]
            / "src/twoworlds/content/scripts"
            / story
            / f"{version}.json"
        )
        content = json.loads(declaration.read_text("utf-8"))
        private_text = [clue["text"] for clue in content["clues"]]
        private_text.extend(
            asset["transcript"] for asset in content["media"] if asset.get("transcript")
        )

        def audit_console(event):
            # Inspect application console calls, excluding browser-generated network diagnostics.
            # Keep only a count marker, never log arguments or resource URLs.
            arguments = json.dumps(event["args"], ensure_ascii=False)
            if ("/api/saves/" in arguments and "/media/" in arguments) or any(
                value in arguments for value in private_text
            ):
                unsafe_messages.append(True)

        output = os.environ.get("TW_MEDIA_SAMPLE_FILE")
        profile = os.environ.get("TW_MEDIA_PROFILE", "pc-standard")
        for index, actor in enumerate((a, b)):
            viewport = {"width": 390, "height": 844} if mobile and index == 0 else None
            dpr = 1
            if output:
                width, height, dpr = PROFILES[profile]
                viewport = {"width": width, "height": height}
            context = browser.new_context(viewport=viewport, device_scale_factor=dpr)
            context.add_cookies(
                [
                    {
                        "name": "tw_session",
                        "value": actor.token,
                        "url": api,
                        "httpOnly": True,
                    }
                ]
            )
            page = context.new_page()
            console = context.new_cdp_session(page)
            console.on("Runtime.consoleAPICalled", audit_console)
            console.send("Runtime.enable")
            if output:
                samples.append(MediaSample(page))
            if init_script:
                page.add_init_script(init_script)
            page.goto(f"{ui}/saves/{save['id']}" + ("?preview=3d" if preview else ""))
            heading = "信号验证" if story == "lighthouse" else "把回声送出去"
            expect(page.get_by_role("heading", name=heading)).to_be_visible()
            pages.append(page)

        try:
            yield pages, lambda version: both_see(pages, version)
            assert not unsafe_messages, (
                "Private media or clue found in an application log"
            )
            for sample, role in zip(samples, ("a", "b")):
                sample.write(output, story, profile, role, browser.version)
        finally:
            browser.close()


def disconnect(page, websocket):
    # Chromium can emit socketerror before close when network is disabled.
    closed = []
    websocket.on("close", lambda _: closed.append(True))
    if websocket.is_closed():
        closed.append(True)
    page.bring_to_front()
    page.context.set_offline(True)
    page.wait_for_function("navigator.onLine === false")
    # Network emulation can leave an existing WebSocket open. Notify the app
    # after Chromium is offline, as in the live 3D flow, then wait for close.
    page.evaluate("window.dispatchEvent(new Event('offline'))")
    expect(page.get_by_text("实时连接已中断，正在等待重新同步。")).to_be_visible()
    deadline = monotonic() + 8
    while not closed and not websocket.is_closed() and monotonic() < deadline:
        page.wait_for_timeout(25)
    # While network emulation is offline, Chromium can hold an already-closed JS
    # WebSocket in CLOSING until packets resume; callers verify final closure then.
    return bool(closed or websocket.is_closed())


def both_see(pages, version):
    for page in pages:
        expect(page.locator('[data-test="save-entry"]')).to_have_attribute(
            "data-version", str(version), timeout=10_000
        )


def show_game_section(page, label):
    tabs = page.get_by_role("navigation", name="手机游戏分区")
    if tabs.is_visible():
        button = tabs.get_by_role("button", name=label, exact=True)
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")


def complete_signal(pages, both_see, *, rejected=None):
    keeper, observer = pages
    for version, page in enumerate(pages, 1):
        page.locator('form[data-kind="inspect"] button').click()
        both_see(version)
    filter_action = observer.locator('form[data-kind="set_filter"]')
    filter_action.locator('select[name="filter"]').select_option(label="琥珀色")
    filter_action.locator("button").click()
    both_see(3)
    expect(observer.get_by_text("当前滤镜amber", exact=False)).to_be_visible()

    emitter = keeper.locator('form[data-kind="set_emitter"]')
    emitter.locator('select[name="angle"]').select_option(label="90°")
    emitter.locator("button").click()
    both_see(4)
    show_game_section(keeper, "设备")
    expect(
        keeper.get_by_text("发射器当前角度90°，光型steady。", exact=False)
    ).to_be_visible()
    show_game_section(keeper, "行动")
    emitter.locator('select[name="angle"]').select_option(label="90°")
    emitter.locator('select[name="pattern"]').select_option(label="脉冲")
    emitter.locator("button").click()
    both_see(5)
    keeper.get_by_role("button", name="标记光型变化").click()
    both_see(6)
    observer.get_by_role("button", name="确认前后光束对照").click()
    both_see(7)
    observer.get_by_role("button", name="发出挑战").click()
    both_see(8)
    expect(keeper.get_by_text("当前挑战：短、长")).to_be_visible()
    expect(observer.get_by_text("维护带：", exact=False)).to_have_count(0)

    keeper.get_by_label("第一拍").select_option("short")
    keeper.get_by_label("第二拍").select_option("long")
    answer = keeper.get_by_role("button", name="提交回信")
    if rejected:
        rejected(keeper, answer.click, "ECHO_REPLY_WRONG")
    else:
        answer.click()
        expect(keeper.get_by_text("回信节拍不匹配", exact=False)).to_be_visible()
    keeper.get_by_label("第一拍").select_option("long")
    keeper.get_by_label("第二拍").select_option("short")
    keeper.get_by_role("button", name="提交回信").click()
    both_see(9)
    observer.get_by_role("button", name="核验回信").click()
    both_see(10)
    expect(observer.get_by_text("我的回信", exact=False)).to_have_count(0)
    observer.get_by_role("button", name="锁定信号").click()
    both_see(11)


def play(root, api, ui):
    with game_pages(root, api, ui, "1.1.0") as (pages, both_see):
        complete_signal(pages, both_see)
        for page in pages:
            expect(page.get_by_text("信号已锁定", exact=True)).to_be_visible()
            expect(page.locator('[data-test="save-entry"]')).to_have_attribute(
                "data-scene", "repair"
            )
            page.reload()
            expect(page.get_by_text("信号已锁定", exact=True)).to_be_visible()
            expect(page.get_by_role("button", name="锁定信号")).to_have_count(0)


if __name__ == "__main__":
    main()
