"""Play the local Demo from its public home page with two isolated Cookie jars."""

from contextlib import ExitStack, nullcontext
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.parse import urlparse

import httpx
from playwright.sync_api import expect, sync_playwright

from tests.identity_support import PASSWORD, unique_email
from tests.lighthouse_cutscene_browser import OBSERVE, decorate, rejected
from tests.lighthouse_signal_browser import both_see
from tests.lighthouse_tide_browser import play as play_tide
from tests.restart_support import until
from tests.starline_endings_browser import dismiss_rail_or_ending, finish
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


def join_room(a, b, ui, console):
    register(a, ui, "试玩角色 A", console)
    register(b, ui, "试玩角色 B", console)
    a.locator('[data-test="create-pair"]').click()
    b.goto(a.locator("#invite-link").input_value())
    b.get_by_role("link", name="进入我的房间").click()
    b.locator('[data-test="join-pair"]').click()
    for page in (a, b):
        expect(page.get_by_role("heading", name="双方已就位")).to_be_visible()


def open_story(pages, title, *, from_game=False):
    for page, role, action in zip(
        pages, ("a", "b"), ("start-save", "continue-save"), strict=True
    ):
        link = "返回书架" if from_game else "进入剧本书架"
        page.get_by_role("link", name=link, exact=False).click()
        card = page.locator('[data-test="script-card"]').filter(has_text=title)
        expect(card).to_have_count(1)
        if role == "a":
            card.locator("select").select_option("1.2.0")
        card.locator(f'[data-test="{action}"]').click()
        save = page.locator('[data-test="save-entry"]')
        expect(save).to_have_attribute("data-content-version", "1.2.0")
        expect(save).to_have_attribute("data-role", role)
    assert pages[0].url == pages[1].url


def play(ui, console, restart):
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
        a = browser.new_context(viewport={"width": 390, "height": 844}).new_page()
        b = browser.new_context().new_page()
        pages = (a, b)
        join_room(a, b, ui, console)
        open_story(pages, "末班星轨")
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


def verify_demo_shot(panel, shot):
    candidate = ROOT / f"frontend/src/3d/assets/cinematics/{shot}.json"
    caption = json.loads(candidate.read_text("utf-8"))["captions"][0]
    video = panel.locator("video")
    expect(video).to_have_count(1)
    element = video.element_handle()
    assert element is not None
    source = element.evaluate(
        """(video, time) => new Promise((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error('no decoded video frame')), 5000);
        function frame(_, {mediaTime}) {
            if (mediaTime < time - 0.06) return video.requestVideoFrameCallback(frame);
            clearTimeout(timer);
            video.pause();
            resolve([video.videoWidth, video.videoHeight, video.currentSrc]);
        }
        video.currentTime = time;
        video.requestVideoFrameCallback(frame);
    })""",
        (caption["start"] + caption["end"]) / 2,
    )
    assert source[:2] == [1280, 720]
    assert urlparse(source[2]).path.rsplit("/", 1)[-1] in {
        f"{shot}.mp4",
        f"{shot}.webm",
    }
    expect(panel.locator("[data-cutscene-caption]")).to_have_text(caption["text"])
    expect(panel.get_by_role("button", name="播放演出声音")).to_have_count(0)
    expect(panel.get_by_text("演出声音暂不可用。")).to_have_count(0)
    cue = panel.get_attribute("data-cutscene")
    natural = shot == "signal_lock" or cue.startswith(
        ("b_", "boarding_b_", "completed_b_")
    )
    if natural:
        assert element.evaluate("""video => new Promise((resolve, reject) => {
            const timer = setTimeout(() => reject(new Error('no video ended event')), 5000);
            video.addEventListener('ended', event => {
                clearTimeout(timer);
                resolve(event.isTrusted);
            }, {once: true});
            video.currentTime = video.duration - 0.15;
            video.play().catch(reject);
        })""")
    else:
        panel.get_by_role("button", name="跳过演出").click()
    expect(panel).to_have_count(0)
    assert element.evaluate("video => video.paused && !video.hasAttribute('src')")
    print(
        f"Demo candidate {shot} ({cue}): decoded, timed caption, "
        f"{'ended' if natural else 'skipped'}, released"
    )


def play_cinematics(root, api, ui, console):
    with httpx.Client(base_url=api, trust_env=False) as http:
        scripts = http.get("/api/scripts").raise_for_status().json()
        assert {(item["id"], item["content_version"]) for item in scripts} == {
            (story, version)
            for story in ("starline", "lighthouse")
            for version in ("1.0.0", "1.2.0")
        }
    with httpx.Client(base_url=ui, trust_env=False) as http:
        manifest = http.get("/manifest.webmanifest").raise_for_status()
        assert (
            manifest.headers["content-type"].split(";", 1)[0]
            == "application/manifest+json"
        )
        assert manifest.json()["name"] == "TwoWorlds"
        head = http.head("/manifest.webmanifest").raise_for_status()
        assert (
            head.headers["content-type"] == manifest.headers["content-type"]
            and not head.content
        )
        assert 'rel="manifest"' in http.get("/").raise_for_status().text

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
        a = browser.new_context(viewport={"width": 390, "height": 844}).new_page()
        b = browser.new_context().new_page()
        pages = (a, b)
        audio_requests = []
        lighthouse_failures = []
        for page in pages:
            page.add_init_script(OBSERVE)
            page.on(
                "requestfailed",
                lambda request: (
                    lighthouse_failures.append(request.failure)
                    if request.resource_type == "media"
                    and "lighthouse-study.webm" in request.url
                    else None
                ),
            )
            page.on(
                "request",
                lambda request: (
                    audio_requests.append(urlparse(request.url).path.rsplit("/", 1)[-1])
                    if "/media/" in request.url
                    else None
                ),
            )
        join_room(a, b, ui, console)
        open_story(pages, "末班星轨")

        def version(number):
            both_see(pages, number)

        def install(press):
            for page in pages:
                page.evaluate(
                    "path => cutsceneCheck.heldRead = path",
                    "/api" + urlparse(page.url).path,
                )
            press()

        def installed(views):
            dismiss_rail_or_ending(views, "rail_join", verify=verify_demo_shot)
            for page in views:
                page.evaluate("cutsceneCheck.heldRead = null")

        exercise_survey(pages, version, install=install, installed=installed)
        finish(
            pages,
            version,
            "return_station",
            thorough=False,
            api=api,
            verify=verify_demo_shot,
        )
        open_story(pages, "跨时灯塔", from_game=True)
        lighthouse = a.url
        npc = a.locator(".npc-drawer")
        npc.get_by_text("询问潮汐记录员", exact=True).click()
        expect(npc.get_by_role("textbox", name="你的问题")).to_be_visible()
        expect(a.locator('form[data-kind="talk"]')).to_have_count(0)
        npc.get_by_role("button", name="查看场景提示").click()
        expect(npc.get_by_text("提示 1", exact=False)).to_be_visible()
        expect(npc.get_by_text("提示 2", exact=False)).to_have_count(0)
        npc.get_by_role("button", name="查看下一条提示").click()
        expect(npc.get_by_text("提示 2", exact=False)).to_be_visible()
        npc.get_by_text("询问潮汐记录员", exact=True).click()
        play_tide(
            root,
            api,
            ui,
            open_game=lambda *_args, **_kwargs: nullcontext((pages, version)),
            endings=("guide_now",),
            decorate=lambda *args: decorate(
                *args, verify=verify_demo_shot, both_dynamic=True
            ),
            rejected=rejected,
        )
        a.get_by_role("link", name="返回书架", exact=False).click()
        expect(
            a.locator('[data-test="script-card"]').filter(has_text="跨时灯塔")
        ).to_be_visible()
        a.goto(lighthouse)
        expect(a.locator('[data-test="save-entry"]')).to_have_attribute(
            "data-role", "a"
        )
        expect(a.locator("[data-cutscene]")).to_have_count(0)
        a.context.add_cookies(b.context.cookies([api]))
        a.reload()
        expect(a.locator('[data-test="save-entry"]')).to_have_attribute(
            "data-role", "b"
        )
        expect(a.locator('[data-test="save-entry"]')).to_have_attribute(
            "data-version", "28"
        )
        expect(a.locator("[data-cutscene]")).to_have_count(0)
        assert not set(audio_requests) & {
            "rail_connection",
            "signal_lock",
            "guide_now_voice",
            "departure_horn",
        }
        assert all(error == "net::ERR_ABORTED" for error in lighthouse_failures), (
            lighthouse_failures
        )
        print(f"Demo lighthouse-study network cancellations: {lighthouse_failures}")
        browser.close()
    print(
        "Demo cinematics: UI registration, shared room, both 1.2.0 scripts and all four candidates passed"
    )


def native(scenario=play, *, cinematics=False):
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

        def read_console():
            return console.read_text("utf-8", errors="replace")

        if cinematics:
            play_cinematics(root, api, ui, read_console)
        else:
            scenario(ui, read_console, restart)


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
    elif sys.argv[1:] == ["--cinematics"]:
        os.environ["VITE_CINEMATIC_CANDIDATES"] = "1"
        native(cinematics=True)
    else:
        native()
