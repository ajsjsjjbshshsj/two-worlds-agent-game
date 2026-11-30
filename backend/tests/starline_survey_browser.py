"""Play Starline S02 and S03 with separate Chromium sessions and SQLite."""

import re
import sys

from playwright.sync_api import expect

from tests.lighthouse_signal_browser import disconnect, game_pages, serve
from tests.lighthouse_tide_browser import choose


def play(root, api, ui):
    with game_pages(root, api, ui, "1.2.0", story="starline", mobile=True) as (
        pages,
        both_see,
    ):
        exercise_survey(pages, both_see)


def play_live(root, api, ui):
    observe = """(() => {
        window.starlineCues = [];
        window.starlineSockets = [];
        const getContext = HTMLCanvasElement.prototype.getContext;
        HTMLCanvasElement.prototype.getContext = function(type, options) {
            return getContext.call(this, type, type === 'webgl2'
                ? {...options, preserveDrawingBuffer: true}
                : options);
        };
        window.WebSocket = new Proxy(window.WebSocket, {
            construct(target, args) {
                const socket = new target(...args);
                if (socket.url.includes('/api/ws/saves/')) window.starlineSockets.push(socket);
                return socket;
            }
        });
        const observer = new MutationObserver(entries => {
            for (const entry of entries) {
                const cue = entry.target.dataset.cue;
                if (cue) window.starlineCues.push(cue);
            }
        });
        observer.observe(document, {subtree: true, attributes: true, attributeFilter: ['data-cue']});
    })()"""
    with game_pages(
        root,
        api,
        ui,
        "1.2.0",
        story="starline",
        mobile=True,
        preview=True,
        init_script=observe,
    ) as (
        pages,
        both_see,
    ):
        for page in pages:
            expect(page.locator("canvas[data-engine]")).to_be_visible()
            page.wait_for_function(
                "() => window.starlineSockets.some(s => s.readyState === WebSocket.OPEN)",
                polling=100,
            )
        exercise_survey(pages, both_see, live=True)


def exercise_survey(pages, both_see, *, live=False):
    station, train = pages
    a = station.get_by_role("region", name="断轨定位")
    b = train.get_by_role("region", name="断轨定位")

    def press(panel, text):
        panel.get_by_role("button", name=text, exact=True).click()

    def reject(page, panel, label, code, message):
        if not live:
            press(panel, label)
            expect(page.get_by_text(message, exact=False)).to_be_visible()
            return
        # A periodic snapshot read can clear the UI alert. Assert the actual
        # rejection in the live run, alongside the original 2D UI assertions.
        with page.expect_response(
            lambda r: r.request.method == "POST" and r.url.endswith("/commands")
        ) as result:
            press(panel, label)
        response = result.value
        assert not response.ok and response.json()["error"]["code"] == code

    canvases = [page.locator("canvas[data-engine]") for page in pages]
    statuses = [page.locator(".station-status") for page in pages]
    peak_calls = [0, 0]
    peak_triangles = [0, 0]

    def see(version):
        both_see(version)
        if live:
            for i, canvas in enumerate(canvases):
                expect(canvas).to_be_visible()
                calls = int(canvas.get_attribute("data-draw-calls"))
                triangles = int(canvas.get_attribute("data-triangles"))
                assert 0 < calls <= 30 and 0 < triangles <= 30_000
                peak_calls[i] = max(peak_calls[i], calls)
                peak_triangles[i] = max(peak_triangles[i], triangles)

    def phase(expected):
        for status in statuses:
            expect(status).to_have_attribute("data-survey-phase", expected)

    def cue(page, name):
        page.wait_for_function(
            "(name) => window.starlineCues.includes(name)", arg=name, polling=100
        )

    def pixels(canvas):
        # Capture the rendered WebGL pixels without scrolling the player or
        # waiting for Playwright's element screenshot stability checks.
        return canvas.evaluate("(canvas) => canvas.toDataURL()")

    expect(b.get_by_role("button", name="开启测量批次")).to_have_count(0)
    for version, page in enumerate(pages, 1):
        page.locator('form[data-kind="inspect"] button').click()
        see(version)
    choose(station, "set_echo_gate", "position", "east")
    see(3)
    power = train.locator('form[data-kind="allocate_power"]')
    power.locator('select[name="sonar"]').select_option(label="true")
    power.get_by_role("button").click()
    see(4)
    if live:
        # A real rejected sample cannot alter the public status or cue log.
        reject(
            train,
            train,
            "采集回声轮廓",
            "ECHO_PROFILE_REFLECTION",
            "宽散反射掩盖了轨道回声",
        )
        see(4)
        for page, status in zip(pages, statuses, strict=True):
            expect(status).to_have_attribute("data-echo-verified", "false")
            assert "echo-verified" not in page.evaluate("window.starlineCues")
        before = [pixels(canvas) for canvas in canvases]
    press(station, "朝候车厅展开")
    see(5)
    if live:
        cue(station, "baffle")
        cue(train, "sonar")
        assert all(
            old != pixels(canvas) for old, canvas in zip(before, canvases, strict=True)
        )
        assert "sonar" not in station.evaluate("window.starlineCues")
        assert "baffle" not in train.evaluate("window.starlineCues")
    press(train, "采集回声轮廓")
    see(6)
    if live:
        for page, status in zip(pages, statuses, strict=True):
            expect(status).to_have_attribute("data-echo-verified", "true")
            cue(page, "echo-verified")
            expect(status).not_to_contain_text(re.compile(r"窄峰|维修图|候选"))
        print(
            "Starline live S02: private feedback and public verification passed",
            flush=True,
        )

    # Exercise a near-first batch, unsuitable marker, unreadable near aim,
    # and a recovery from an accepted far sample with no intersection.
    press(b, "开启测量批次")
    see(7)
    if live:
        phase("collecting")
        cue(train, "batch")
    expect(b.get_by_role("button", name="桥侧锚点")).to_have_count(0)
    reject(train, b, "近端反光", "TRACK_SAMPLE_UNREADABLE", "近端反光使读数不可用")
    see(7)
    press(b, "近端锚点")
    see(8)
    if live:
        cue(train, "near")
        assert "near" not in station.evaluate("window.starlineCues")
    expect(b.get_by_text("近端候选", exact=False)).to_be_visible()
    expect(a.get_by_text("bridge_1", exact=False)).to_have_count(0)
    expect(b.get_by_role("button", name="桥侧锚点")).to_have_count(0)
    reject(
        station, a, "候车窗反光点", "TRACK_REFERENCE_UNSUITABLE", "该标记不适合作参照"
    )
    both_see(8)
    a.get_by_role("button", name="主桥标钉").press("Enter")
    see(9)
    if live:
        cue(station, "reference")
        assert "reference" not in train.evaluate("window.starlineCues")
    expect(b.get_by_text("近端候选", exact=False)).to_be_visible()
    expect(b.get_by_text("维修图", exact=False)).to_have_count(0)
    press(b, "远端边缘")
    both_see(10)
    if live:
        cue(train, "far")
        assert "far" not in station.evaluate("window.starlineCues")
    reject(train, b, "复核双参照", "TRACK_NO_OVERLAP", "两份测量没有交集")
    both_see(10)
    press(b, "重开测量批次")
    both_see(11)
    press(b, "近端锚点")
    both_see(12)
    press(b, "桥侧锚点")
    both_see(13)
    press(b, "复核双参照")
    see(14)
    if live:
        phase("verified")
        for page in pages:
            cue(page, "survey-verified")
    expect(a.get_by_text("定位已复核", exact=False)).to_be_visible()
    expect(a.get_by_text("施工位置 ·", exact=False)).to_have_count(0)

    choose(station, "set_echo_gate", "position", "west")
    see(15)
    expect(b.get_by_role("button", name="发布施工位置")).to_have_count(0)
    expect(b.get_by_text("近端候选", exact=False)).to_have_count(0)
    choose(station, "set_echo_gate", "position", "east")
    see(16)
    if live:
        assert (
            train.evaluate("window.starlineCues.filter(c => c === 'sonar').length") >= 3
        )
    press(a, "主桥标钉")
    both_see(17)
    press(b, "开启测量批次")
    both_see(18)
    press(b, "近端锚点")
    both_see(19)
    press(b, "桥侧锚点")
    both_see(20)
    press(b, "复核双参照")
    see(21)

    expect(a.get_by_role("button", name="撤销参照")).to_be_enabled()
    if live:
        phase("verified")
        print(
            "Starline live S03: private samples and public verification passed",
            flush=True,
        )
    else:
        with station.expect_websocket(
            predicate=lambda ws: "/api/ws/saves/" in ws.url
        ) as connection:
            station.reload()
        see(21)
        expect(a.get_by_role("button", name="撤销参照")).to_be_enabled()

    time_origin = station.evaluate("performance.timeOrigin")
    if live:
        station.bring_to_front()
        old_socket = station.wait_for_function(
            """() => {
            const index = window.starlineSockets.findLastIndex(s => s.readyState === WebSocket.OPEN);
            return index < 0 ? null : {index};
        }""",
            polling=100,
        ).json_value()["index"]
        station.context.set_offline(True)
        station.wait_for_function("navigator.onLine === false", polling=100)
        # DevTools network emulation does not emit these events consistently.
        # Notify the app only after the real browser network state has changed.
        station.evaluate("window.dispatchEvent(new Event('offline'))")
        station.wait_for_function(
            "(index) => window.starlineSockets[index].readyState >= WebSocket.CLOSING",
            arg=old_socket,
            polling=100,
        )
    else:
        disconnect(station, connection.value)
    press(b, "发布施工位置")
    expect(b.get_by_text("施工位置 · bridge_2")).to_be_visible()
    expect(a.get_by_text("施工位置 ·", exact=False)).to_have_count(0)
    if live:
        # Timed polling avoids relying on RAF in a page that the other
        # player's interaction may have backgrounded on the headless runner.
        station.bring_to_front()
        station.context.set_offline(False)
        station.wait_for_function("navigator.onLine === true", polling=100)
        station.evaluate("window.dispatchEvent(new Event('online'))")
        station.wait_for_function(
            "(index) => window.starlineSockets.slice(index + 1).some(s => s.readyState === WebSocket.OPEN)",
            arg=old_socket,
            polling=100,
        )
        station.wait_for_function(
            "(index) => window.starlineSockets[index].readyState === WebSocket.CLOSED",
            arg=old_socket,
            polling=100,
        )
    else:
        with station.expect_websocket(predicate=lambda ws: "/api/ws/saves/" in ws.url):
            station.context.set_offline(False)
    see(22)
    if live:
        phase("published")
        cue(train, "published")
        # A recovered an already-published state and must not replay its cue.
        expect(canvases[0]).not_to_have_attribute("data-cue", re.compile(".+"))
        assert "published" not in station.evaluate("window.starlineCues")
        before = [pixels(canvas) for canvas in canvases]
        print(
            "Starline live S03: offline publication and WebSocket recovery passed",
            flush=True,
        )
    assert station.evaluate("performance.timeOrigin") == time_origin
    expect(a.get_by_text("施工位置 · bridge_2")).to_be_visible()
    assert a.bounding_box()["width"] <= 390
    assert a.evaluate("(panel) => panel.scrollWidth <= panel.clientWidth")
    press(a, "安装已发布导轨")
    see(23)
    if live:
        phase("installed")
        assert all(
            old != pixels(canvas) for old, canvas in zip(before, canvases, strict=True)
        )
        # A normal HTTP poll may deliver version 23 before the WebSocket.
        # A later duplicate must not play an animation for that restored state.
        # Both delivery paths must draw the installed rail in the actual canvas.
        installed_cues = [
            page.evaluate(
                "window.starlineCues.filter(cue => cue === 'installed').length"
            )
            for page in pages
        ]
        assert all(count <= 1 for count in installed_cues)
        print(f"Starline installed: A/B animation counts {installed_cues}", flush=True)
    for page, panel in ((station, a), (train, b)):
        expect(panel.get_by_text("导轨已安装，回声闸已锁定。")).to_be_visible()
        page.reload()
        expect(panel.get_by_text("导轨已安装，回声闸已锁定。")).to_be_visible()
        expect(page.locator('[data-test="save-entry"]')).to_contain_text("boarding")
        expect(page.locator('form[data-kind="dispatch_train"]')).to_have_count(0)
    if live:
        phase("installed")
        for page, canvas in zip(pages, canvases, strict=True):
            expect(canvas).not_to_have_attribute("data-cue", re.compile(".+"))
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        print(
            "Starline live WebGL2 through version 23: "
            f"A/B peak draw calls {peak_calls}, triangles {peak_triangles}"
        )
    both_see(23)
    print(
        "Starline S03 dual Chromium: errors, stale-evidence reset, publication, real WS reconnect and installation passed"
    )


if __name__ == "__main__":
    serve(play_live if "--3d" in sys.argv else play, "1.2.0", story="starline")
