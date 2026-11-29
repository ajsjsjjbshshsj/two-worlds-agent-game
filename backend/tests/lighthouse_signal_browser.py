"""Run an isolated dual-browser L03 smoke with synthetic release media.

From backend: uv run --locked python -m tests.lighthouse_signal_browser
Set CHROMIUM_PATH to use a system Chromium instead of Playwright's installation.
"""

import os
import re
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory

import httpx
from playwright.sync_api import expect, sync_playwright

from tests.contracts.support import Platform
from tests.identity_support import ORIGIN, unique_email
from tests.restart_support import config, register, server, until


def ready(url):
    try:
        return httpx.get(url, timeout=1, trust_env=False).is_success
    except httpx.ConnectError:
        return False


def main():
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    ui = f"http://127.0.0.1:{port}"
    with TemporaryDirectory(prefix="twoworlds-l03-browser-") as directory:
        root = Path(directory)
        env, api = config(root, "sqlite", origin=f"{ORIGIN},{ui}", signal_content=True)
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
                play(root, api, ui)
            finally:
                vite.terminate()
    print(
        "L03 dual Chromium: two sessions, UI contrast, wrong reply, retry, verify, lock and reload passed"
    )


def play(root, api, ui):
    with httpx.Client(base_url=api, trust_env=False) as http:
        game = Platform(http, lambda: None)
        a = register(http, root, unique_email(), "守灯人")
        b = register(http, root, unique_email(), "观测者")
        _, _, pair = game.pair(a=a, b=b)
        save = game.save(a, pair, version="1.1.0")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_PATH")
        )
        pages = []
        for actor in (a, b):
            context = browser.new_context()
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
            page.goto(f"{ui}/saves/{save['id']}")
            expect(page.get_by_role("heading", name="信号验证")).to_be_visible()
            pages.append(page)

        keeper, observer = pages

        def both_see(version):
            for page in pages:
                expect(page.locator('[data-test="save-entry"]')).to_contain_text(
                    re.compile(rf"进度\s+{version}\b"), timeout=10_000
                )

        for version, page in enumerate(pages, 1):
            page.locator('form[data-kind="inspect"] button').click()
            both_see(version)
        filter_action = observer.locator('form[data-kind="set_filter"]')
        filter_action.locator('select[name="filter"]').select_option(label="amber")
        filter_action.locator("button").click()
        both_see(3)
        expect(observer.get_by_text("当前滤镜amber", exact=False)).to_be_visible()

        emitter = keeper.locator('form[data-kind="set_emitter"]')
        emitter.locator('select[name="angle"]').select_option(label="90")
        emitter.locator("button").click()
        both_see(4)
        expect(
            keeper.get_by_text("发射器当前角度90°，光型steady。", exact=False)
        ).to_be_visible()
        emitter.locator('select[name="angle"]').select_option(label="90")
        emitter.locator('select[name="pattern"]').select_option(label="pulse")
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
        keeper.get_by_role("button", name="提交回信").click()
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
        for page in pages:
            expect(page.get_by_text("信号已锁定", exact=True)).to_be_visible()
            expect(page.locator('[data-test="save-entry"]')).to_contain_text("repair")
            page.reload()
            expect(page.get_by_text("信号已锁定", exact=True)).to_be_visible()
            expect(page.get_by_role("button", name="锁定信号")).to_have_count(0)
        browser.close()


if __name__ == "__main__":
    main()
