"""Play the local Demo from its public home page with two isolated Cookie jars."""

from contextlib import ExitStack
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import httpx
from playwright.sync_api import expect, sync_playwright

from tests.identity_support import PASSWORD, unique_email
from tests.lighthouse_signal_browser import both_see
from tests.restart_support import until
from tests.starline_survey_browser import exercise_survey
from twoworlds.demo_content import generate_demo_content

ROOT = Path(__file__).resolve().parents[2]


def wait_ready(url, process=None):
    deadline = monotonic() + 60
    with httpx.Client(trust_env=False, timeout=5) as http:
        while monotonic() < deadline:
            if process and process.poll() is not None:
                raise AssertionError(f"Demo process exited with {process.returncode}")
            try:
                if http.get(url).is_success:
                    return
            except (httpx.ConnectError, httpx.TimeoutException):
                pass
            sleep(0.25)
    raise AssertionError("Local Demo did not become ready within 60 seconds")


def register(page, ui, name, console):
    email = unique_email()
    page.goto(ui)
    expect(page.locator('[data-test="local-demo-banner"]')).to_contain_text(
        "本地试玩版 · 合成占位素材 · 非正式发布内容"
    )
    page.get_by_role("button", name="立即注册").click()
    page.locator("#email").fill(email)
    page.locator("#display-name").fill(name)
    page.locator("#password").fill(PASSWORD)
    page.locator("#confirm-password").fill(PASSWORD)
    page.locator('[data-test="send-code"]').click()
    pattern = re.compile(rf"to={re.escape(email)} purpose=register code=(\d{{6}})")
    code = until(lambda: pattern.search(console()))
    page.locator("#verification-code").fill(code[1])
    page.get_by_role("button", name="注册并登录").click()
    expect(page.get_by_role("heading", name="我的双人房间")).to_be_visible()
    return email


def play(ui, console, restart):
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
        a = browser.new_context(viewport={"width": 390, "height": 844}).new_page()
        b = browser.new_context().new_page()
        register(a, ui, "站台试玩", console)
        register(b, ui, "列车试玩", console)
        a.locator('[data-test="create-pair"]').click()
        b.goto(a.locator("#invite-link").input_value())
        b.get_by_role("link", name="进入我的房间").click()
        b.locator('[data-test="join-pair"]').click()
        expect(b.get_by_role("heading", name="双方已就位")).to_be_visible()
        expect(a.get_by_role("heading", name="双方已就位")).to_be_visible()
        for page, action in ((a, "start-save"), (b, "continue-save")):
            page.get_by_role("link", name="进入剧本书架").click()
            cards = page.locator('[data-test="script-card"]').filter(
                has_text="末班星轨"
            )
            expect(cards).to_have_count(1)
            if page == a:
                cards.locator("select").select_option("1.2.0")
            cards.locator(f'[data-test="{action}"]').click()
            expect(page.locator('[data-test="save-entry"]')).to_have_attribute(
                "data-content-version", "1.2.0"
            )
        assert a.url == b.url
        pages = (a, b)
        exercise_survey(pages, lambda version: both_see(pages, version))
        restart()
        for page, role in ((a, "A"), (b, "B")):
            page.reload()
            expect(page.locator('[data-test="save-entry"]')).to_have_attribute(
                "data-role", role.lower(), timeout=30000
            )
            expect(page.locator('[data-test="save-entry"]')).to_have_attribute(
                "data-scene", "boarding"
            )
            expect(page.get_by_text("轨道回声已复核", exact=True)).to_be_visible()
            expect(page.get_by_text("施工位置 · bridge_2")).to_be_visible()
        both_see(pages, 23)
        browser.close()
    print("Demo: UI registration, room, both roles, S02/S03, restart at v23 passed")


def native(scenario=play):
    # This path exercises the Windows host filesystem and the real Demo launcher.
    with TemporaryDirectory() as temporary, ExitStack() as stack:
        root = Path(temporary)
        generate_demo_content(root / "bundle")
        with socket.socket() as api_socket, socket.socket() as ui_socket:
            for sock in (api_socket, ui_socket):
                sock.bind(("127.0.0.1", 0))
            api_port, ui_port = (s.getsockname()[1] for s in (api_socket, ui_socket))
        api, ui = (f"http://127.0.0.1:{port}" for port in (api_port, ui_port))
        console = root / "console.log"
        log = stack.enter_context(console.open("ab"))
        env = os.environ | dict(
            TWOWORLDS_MODE="demo",
            TWOWORLDS_STORAGE_BACKEND="sqlite",
            TWOWORLDS_HOST="127.0.0.1",
            TWOWORLDS_PORT=str(api_port),
            TWOWORLDS_SQLITE_PATH=str(root / "demo.db"),
            TWOWORLDS_DEMO_PUBLICATION_ROOT=str(root / "bundle/releases"),
            TWOWORLDS_ALLOWED_ORIGINS=ui,
            TWOWORLDS_EMAIL_MODE="console",
            TWOWORLDS_AI_MODE="demo",
            TWOWORLDS_SHOW_UNRELEASED="true",
            TWOWORLDS_VERIFICATION_SECRET=os.urandom(32).hex(),
        )

        def start(args, **kwargs):
            proc = stack.enter_context(
                subprocess.Popen(args, stdout=log, stderr=log, **kwargs)
            )
            stack.callback(proc.terminate)
            return proc

        def backend():
            proc = start([sys.executable, "-m", "twoworlds.server"], env=env)
            wait_ready(api + "/api/scripts", proc)
            return proc

        first = backend()
        start(
            [
                "node",
                "node_modules/vite/bin/vite.js",
                "--host",
                "127.0.0.1",
                "--port",
                str(ui_port),
                "--strictPort",
            ],
            cwd=ROOT / "frontend",
            env=os.environ | dict(VITE_API_BASE_URL=api, VITE_DEMO_MODE="true"),
        )
        wait_ready(ui)

        def restart():
            first.terminate()
            first.wait(timeout=15)
            backend()

        scenario(ui, lambda: console.read_text("utf-8", errors="replace"), restart)


if __name__ == "__main__":
    if sys.argv[1:] == ["--compose"]:
        # Operate only on this dedicated acceptance project.
        compose = [
            "docker",
            "compose",
            "-p",
            "tw55-qa",
            "-f",
            str(ROOT / "compose.demo.yml"),
        ]
        ui = "http://127.0.0.1:8080"

        def restart():
            subprocess.run([*compose, "restart", "backend"], check=True)
            wait_ready(ui + "/api/scripts")

        wait_ready(ui + "/api/scripts")
        play(
            ui,
            lambda: subprocess.check_output([*compose, "logs", "backend"]).decode(),
            restart,
        )
    else:
        native()
