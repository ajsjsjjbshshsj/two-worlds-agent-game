"""Exercise candidate decoding and cancellation in Chromium with HTTP/WS fixtures."""

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "frontend/src/3d/assets/cinematics"
SCRIPTS = ROOT / "backend/src/twoworlds/content/scripts"
SHOTS = (
    (
        "rail_join",
        "starline",
        "survey",
        "boarding",
        "rail_installed",
        "rail_installed",
        ("boarding_a_rail_connection", "boarding_b_station_ambience"),
    ),
    (
        "homecoming",
        "starline",
        "decision",
        "completed",
        "game_completed",
        "return_station",
        ("completed_a_return_station_a", "completed_b_return_station_b"),
    ),
    (
        "signal_lock",
        "lighthouse",
        "calibration",
        "repair",
        "signal_locked",
        "signal_locked",
        ("a_signal_locked", "b_signal_locked"),
    ),
    (
        "guide_ship",
        "lighthouse",
        "decision",
        "completed",
        "game_completed",
        "guide_now",
        ("a_guide_now", "b_guide_now"),
    ),
)


def projected_cue(script, scene, role, cue_id):
    """Use the real 1.2.0 cue assets in the otherwise synthetic snapshot."""
    definition = json.loads((SCRIPTS / script / "1.2.0.json").read_text("utf-8"))
    (role_scene,) = (
        entry
        for entry in definition["presentation"]
        if entry["scene_id"] == scene and entry["role"] == role
    )
    (cue,) = (entry for entry in role_scene["cues"] if entry["id"] == cue_id)
    assets = {entry["id"]: entry for entry in definition["media"]}
    assert cue["asset_ids"], cue_id
    return dict(
        id=cue_id,
        alt_text=cue["alt_text"],
        assets=[
            dict(
                asset_id=asset_id,
                kind=assets[asset_id]["kind"],
                alt_text=assets[asset_id]["alt_text"],
                transcript=assets[asset_id].get("transcript"),
            )
            for asset_id in cue["asset_ids"]
        ],
    )


def frame_sample(page):
    return page.evaluate("""async () => {
      const times = []
      for (let i = 0; i < 25; i++) times.push(await new Promise(requestAnimationFrame))
      const frames = times.slice(1).map((time, i) => time - times[i])
      frames.sort((a, b) => a - b)
      return {p95_ms: frames[22], samples: frames.length}
    }""")


def exercise(
    page, base, shot, role, *, mode="play", output=None, quality=None, vp9=False
):
    name, script, initial, scene, kind, subject, cues = shot
    cue = cues[role == "b"]
    if vp9:
        page.add_init_script("""const capability = HTMLMediaElement.prototype.canPlayType;
            HTMLMediaElement.prototype.canPlayType = function (mime) {
              return mime.includes('avc1') ? '' : capability.call(this, mime);
            };""")
    captions = json.loads((ASSETS / f"{name}.json").read_text("utf-8"))["captions"]
    page.goto(base)
    fixture = page.evaluate("""async () => ({
        me: (await import('/tests/fixtures.ts')).me,
        save: (await import('/tests/resource-fixtures.ts')).snapshot
    })""")
    save = fixture["save"]
    save.update(role=role, script_id=script, script_version="1.2.0", scene_id=initial)
    page.route("**/api/me", lambda route: route.fulfill(json=fixture["me"]))
    page.route("**/api/saves/save_one", lambda route: route.fulfill(json=save))
    alternate = {**save, "id": "save_other", "role": "b" if role == "a" else "a"}
    page.route("**/api/saves/save_other", lambda route: route.fulfill(json=alternate))
    presentation_cue = projected_cue(script, scene, role, cue)
    audio_requests = []

    def missing_audio(route):
        audio_requests.append(urlsplit(route.request.url).path)
        route.fulfill(status=503, json={"error": {"code": "CONTENT_UNAVAILABLE"}})

    for asset in presentation_cue["assets"]:
        if asset["kind"] != "image":
            page.route(f"**/api/saves/*/media/{asset['asset_id']}", missing_audio)
    sockets = []

    def connect(ws):
        sockets.append(ws)
        ws.send(
            json.dumps(
                {
                    "type": "snapshot",
                    "save": alternate if ws.url.endswith("/save_other") else save,
                }
            )
        )

    page.route_web_socket("**/api/ws/saves/*", connect)
    media = []
    cdp = page.context.new_cdp_session(page)
    cdp.send("Network.enable")
    video_ids = set()
    media_bytes = []

    def mark_video(event):
        path = urlsplit(event["request"]["url"]).path
        if event["type"] == "Media" and path.endswith((".mp4", ".webm")):
            video_ids.add(event["requestId"])

    cdp.on("Network.requestWillBeSent", mark_video)
    cdp.on(
        "Network.dataReceived",
        lambda event: (
            media_bytes.append(event["encodedDataLength"])
            if event["requestId"] in video_ids
            else None
        ),
    )
    page.on(
        "response",
        lambda response: (
            media.append(urlsplit(response.url).path)
            if "/cinematics/" in response.url
            and response.request.resource_type == "media"
            else None
        ),
    )
    # Codec errors and fetch errors must both exercise the native video element.
    if mode in {"fetch-error", "decode-error"}:

        def bad_media(route):
            if route.request.resource_type != "media":
                route.continue_()
                return
            extension = urlsplit(route.request.url).path.rsplit(".", 1)[-1]
            route.fulfill(
                status=404 if mode == "fetch-error" else 200,
                content_type=f"video/{extension}",
                body=b"invalid video",
            )

        for extension in ("mp4", "webm"):
            page.route(f"**/cinematics/{name}.{extension}*", bad_media)
    start = perf_counter()
    query = f"?preview=3d&quality={quality}" if quality else ""
    page.goto(f"{base}/saves/save_one{query}")
    card = page.locator('[data-test="save-entry"]')
    expect(card).to_have_attribute("data-version", str(save["version"]))
    # The lazy component can mount after the first save paints. Wait for its real
    # input state so the next packet cannot become the scheduler's first baseline.
    page.wait_for_function(
        """version => {
        function ready(vnode) {
            if (!vnode) return false;
            const component = vnode.component;
            if (component?.type.__name === 'GameCutscenes') {
                return component.props.ready && component.props.snapshot?.version === version;
            }
            return ready(component?.subTree) || (Array.isArray(vnode.children) && vnode.children.some(ready));
        }
        return ready(document.querySelector('#app').__vue_app__?._instance?.subTree);
    }""",
        arg=save["version"],
    )
    if quality:
        expect(page.locator("canvas[data-engine]")).to_have_attribute(
            "data-quality", quality
        )
    ready_ms = (perf_counter() - start) * 1000
    cutscene = page.locator("[data-cutscene]")
    expect(cutscene).to_have_count(0)
    assert not any(url.endswith((".mp4", ".webm")) for url in media)
    before = frame_sample(page) if mode == "play" else None
    heap_before = cdp.send("Runtime.getHeapUsage")["usedSize"]
    confirm = deepcopy(save)
    confirm.update(
        version=save["version"] + 1, scene_id=scene, completed=scene == "completed"
    )
    confirm["presentation"]["cues"] = [presentation_cue]
    confirm["public"]["recap"]["milestones"] = [
        dict(
            version=confirm["version"],
            ordinal=1,
            kind=kind,
            subject_id=subject,
            text="已确认的剧情事件",
        )
    ]
    if confirm["completed"]:
        confirm["public"]["ending"] = subject
        confirm["public"]["recap"]["ending_id"] = subject
    save.update(confirm)
    delivered = perf_counter()
    sockets[-1].send(json.dumps({"type": "snapshot", "save": confirm}))
    expect(cutscene).to_have_attribute("data-cutscene", cue)
    video = cutscene.locator("video")
    sound_button = cutscene.get_by_role("button", name="播放演出声音")
    sound_error = cutscene.get_by_text("演出声音暂不可用。")
    if mode in {"reduce", "fetch-error", "decode-error"}:
        image = cutscene.locator("img")
        image.evaluate("img => img.decode()")
        assert image.evaluate("img => [img.naturalWidth, img.naturalHeight]") == [
            1280,
            720,
        ]
        expect(cutscene.locator("[data-cutscene-caption]")).not_to_be_empty()
        expect(video).to_have_count(0)
        expect(sound_button).to_have_count(0)
        expect(sound_error).to_have_count(0)
        assert not audio_requests, audio_requests
        if mode == "reduce":
            assert not any(url.endswith((".mp4", ".webm")) for url in media)
        else:
            expect(
                cutscene.get_by_text("视频暂不可用，已显示静态画面。")
            ).to_be_visible()
        cutscene.get_by_role("button", name="继续游戏").click()
        expect(cutscene).to_have_count(0)
        return None
    expect(video).to_have_count(1)
    video.evaluate(
        "video => new Promise(resolve => video.requestVideoFrameCallback(resolve))"
    )
    first_frame_ms = (perf_counter() - delivered) * 1000
    expect(sound_button).to_have_count(0)
    expect(sound_error).to_have_count(0)
    assert not audio_requests, audio_requests
    assert video.evaluate("v => [v.videoWidth, v.videoHeight]") == [1280, 720]
    filename = video.evaluate("v => new URL(v.currentSrc).pathname.split('/').at(-1)")
    assert filename in {f"{name}.mp4", f"{name}.webm"}
    if vp9:
        assert filename.endswith(".webm")
    assert {
        url.rsplit("/", 1)[-1] for url in media if url.endswith((".mp4", ".webm"))
    } == {filename}, media
    decoded = video.element_handle()
    if mode == "offline":
        page.context.set_offline(True)
        page.evaluate("window.dispatchEvent(new Event('offline'))")
        expect(cutscene).to_have_count(0)
        page.context.set_offline(False)
        page.evaluate("window.dispatchEvent(new Event('online'))")
    elif mode in {"switch", "leave"}:
        path = "/saves/save_other" if mode == "switch" else "/"
        # Keep the document alive so the test can inspect the old element.
        page.evaluate(
            "path => document.querySelector('#app').__vue_app__.config.globalProperties.$router.push(path)",
            path,
        )
        if mode == "switch":
            expect(card).to_have_attribute("data-role", alternate["role"])
    else:
        during = frame_sample(page)
        heap_during = cdp.send("Runtime.getHeapUsage")["usedSize"]
        seek = (
            8.1
            if name == "homecoming"
            else (captions[1]["start"] + captions[1]["end"]) / 2
        )
        # A seeking event updates text before Chromium presents the new frame.
        # Wait for a frame at the requested timestamp before recording evidence.
        video.evaluate(
            """(video, time) => new Promise((resolve, reject) => {
            const timer = setTimeout(() => reject(new Error('no decoded frame at seek')), 5000);
            function onFrame(_, {mediaTime}) {
                if (mediaTime >= time - 0.06) {
                    clearTimeout(timer);
                    video.pause();
                    resolve();
                } else video.requestVideoFrameCallback(onFrame);
            }
            video.currentTime = time;
            video.requestVideoFrameCallback(onFrame);
        })""",
            seek,
        )
        expect(cutscene.locator("[data-cutscene-caption]")).to_have_text(
            captions[1]["text"]
        )
        if output:
            cutscene.screenshot(path=output, type="jpeg", quality=82)
        if role == "a":
            video.evaluate(
                "v => { v.currentTime = v.duration - 0.15; return v.play() }"
            )
        else:
            cutscene.get_by_role("button", name="跳过演出").click()
    expect(cutscene).to_have_count(0)
    assert not audio_requests, audio_requests
    assert decoded.evaluate("video => video.paused && !video.hasAttribute('src')")
    after = frame_sample(page) if mode == "play" else None
    heap_after = cdp.send("Runtime.getHeapUsage")["usedSize"]
    transferred = sum(media_bytes)
    page.goto(base + "/saves/save_one")
    expect(card).to_have_attribute("data-version", str(confirm["version"]))
    expect(cutscene).to_have_count(0)
    if mode != "play":
        return None
    encoded = (ASSETS / filename).read_bytes()
    return dict(
        shot=name,
        role=role,
        viewport=page.viewport_size,
        ready_ms=round(ready_ms, 1),
        first_decoded_frame_ms=round(first_frame_ms, 1),
        encoded_file=filename,
        encoded_bytes=len(encoded),
        encoded_sha256=sha256(encoded).hexdigest(),
        decoded_dimensions=[1280, 720],
        cue_assets=[asset["asset_id"] for asset in presentation_cue["assets"]],
        audio_requests=audio_requests,
        media_transfer_bytes=transferred,
        js_heap_bytes=[heap_before, heap_during, heap_after],
        quality=quality,
        raf_before=before,
        raf_during=during,
        raf_after=after,
        src_released=True,
    )


def main():
    base = os.environ.get("LAYOUT_BASE_URL", "http://127.0.0.1:5219")
    out = Path(os.environ.get("CINEMATIC_EVIDENCE", ROOT / "work/r42-browser"))
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        channel = os.environ.get("CINEMATIC_BROWSER_CHANNEL")
        browser = p.chromium.launch(
            channel=channel, executable_path=os.environ.get("CHROMIUM_PATH")
        )
        samples = []
        lifecycle = []
        for i, shot in enumerate(SHOTS):
            for role in ("a", "b"):
                width, height = ((1440, 900), (1280, 800), (430, 932), (390, 844))[
                    (i + 2 * (role == "b")) % 4
                ]
                with browser.new_context(
                    viewport={"width": width, "height": height},
                    reduced_motion="no-preference",
                ) as context:
                    samples.append(
                        exercise(
                            context.new_page(),
                            base,
                            shot,
                            role,
                            output=out / f"{shot[0]}-{role}.jpg",
                        )
                    )
        for mode in (
            "reduce",
            "fetch-error",
            "decode-error",
            "offline",
            "switch",
            "leave",
        ):
            print(f"Chromium lifecycle: {mode} (four shots)", flush=True)
            for shot in SHOTS:
                with browser.new_context(
                    viewport={"width": 390, "height": 844},
                    reduced_motion="reduce" if mode == "reduce" else "no-preference",
                ) as context:
                    exercise(context.new_page(), base, shot, "a", mode=mode)
                    lifecycle.append(dict(shot=shot[0], mode=mode))
        for shot in SHOTS:
            with browser.new_context(viewport={"width": 390, "height": 844}) as context:
                samples.append(exercise(context.new_page(), base, shot, "b", vp9=True))
        if os.environ.get("CINEMATIC_3D_MATRIX") == "1":
            for quality in ("pc-high", "pc-standard", "mobile-standard", "mobile-low"):
                for role in ("a", "b"):
                    width, height = (
                        (390, 844) if quality.startswith("mobile") else (1440, 900)
                    )
                    with browser.new_context(
                        viewport={"width": width, "height": height},
                        reduced_motion="no-preference",
                    ) as context:
                        samples.append(
                            exercise(
                                context.new_page(),
                                base,
                                SHOTS[0],
                                role,
                                quality=quality,
                            )
                        )
        (out / "chromium-samples.json").write_text(
            json.dumps(
                dict(
                    channel=channel or "chromium",
                    browser=browser.version,
                    lifecycle=lifecycle,
                    samples=samples,
                ),
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print(
            f"{channel or 'Chromium'} {browser.version}: {len(samples)} decoded runs and "
            f"{len(lifecycle)} lifecycle cases"
        )


if __name__ == "__main__":
    main()
