"""Play Starline S02 and S03 with separate Chromium sessions and SQLite."""

import re
import sys
from time import monotonic
from urllib.parse import urlparse

from playwright.sync_api import expect

from tests.lighthouse_signal_browser import disconnect, game_pages, serve
from tests.lighthouse_tide_browser import choose
from twoworlds.storage.sqlite import SQLiteRepository


def play(root, api, ui):
    with game_pages(root, api, ui, "1.2.0", story="starline", mobile=True) as (
        pages,
        both_see,
    ):
        exercise_survey(pages, both_see)


def play_live(root, api, ui, *, lose_install_response=False):
    observe = """(() => {
        window.starlineCues = [];
        window.starlineSockets = [];
        window.starlineSocketVersions = [];
        window.starlineRecovery = {online: 0, closes: []};
        window.addEventListener('online', () => { window.starlineRecovery.online += 1; });
        const getContext = HTMLCanvasElement.prototype.getContext;
        HTMLCanvasElement.prototype.getContext = function(type, options) {
            return getContext.call(this, type, type === 'webgl2'
                ? {...options, preserveDrawingBuffer: true}
                : options);
        };
        window.WebSocket = new Proxy(window.WebSocket, {
            construct(target, args) {
                const socket = new target(...args);
                if (socket.url.includes('/api/ws/saves/')) {
                    window.starlineSockets.push(socket);
                    socket.addEventListener('close', event => {
                        window.starlineRecovery.closes.push(event.code);
                    });
                    const versions = [];
                    window.starlineSocketVersions.push(versions);
                    socket.addEventListener('message', event => {
                        const message = JSON.parse(event.data);
                        if (message.type !== 'snapshot') return;
                        versions.push(message.save.version);
                        if (message.save.version >= window.starlineHeldVersion)
                            event.stopImmediatePropagation();
                    });
                }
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
    if lose_install_response:
        observe += """;(() => {
            const fetch = window.fetch.bind(window);
            window.fetch = async (input, init) => {
                const response = await fetch(input, init);
                // Check at delivery to cover reads already in flight when
                // the installation test starts holding HTTP snapshots.
                if (window.starlineHeldRead && init?.method === 'GET' &&
                    new URL(response.url).pathname === window.starlineHeldRead)
                    throw new TypeError('Test held the HTTP save snapshot');
                return response;
            };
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
        exercise_survey(
            pages,
            both_see,
            live=True,
            recovery_db=root / "recovery.sqlite" if lose_install_response else None,
        )


def exercise_survey(
    pages, both_see, *, live=False, recovery_db=None, install=None, installed=None
):
    station, train = pages
    a = station.get_by_role("region", name="断轨定位")
    b = train.get_by_role("region", name="断轨定位")

    def press(panel, text):
        # The live 3D canvas keeps moving, so Playwright's stability wait can
        # expire before the click. The button's own click handler is the
        # command the player uses; the following version check is unchanged.
        button = panel.get_by_role("button", name=text, exact=True)
        expect(button).to_be_enabled()
        page = button.page
        url = page.url
        button.evaluate("element => element.click()")
        if page.url != url:
            raise AssertionError(f"{text} left {url} for {page.url}")

    def reject(page, panel, label, code, message):
        # A periodic snapshot read can clear the UI alert right after 422.
        # Always verify the actual command rejection response, plus the UI notice.
        with page.expect_response(
            lambda r: r.request.method == "POST" and r.url.endswith("/commands")
        ) as result:
            press(panel, label)
        response = result.value
        assert not response.ok and response.json()["error"]["code"] == code
        if not live:
            expect(
                page.get_by_text(message, exact=False)
                .or_(page.get_by_text("服务器明确拒绝了这次操作。", exact=False))
                .first
            ).to_be_visible()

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
    power.locator('select[name="sonar"]').select_option(label="开启")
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

    def latest_open_socket():
        return station.wait_for_function(
            """() => {
            const index = window.starlineSockets.findLastIndex(s => s.readyState === WebSocket.OPEN);
            return index < 0 ? null : {index};
        }""",
            polling=100,
        ).json_value()["index"]

    def drop_live_connection(previous):
        station.bring_to_front()
        station.context.set_offline(True)
        station.wait_for_function("navigator.onLine === false", polling=100)
        # DevTools network emulation does not emit these events consistently.
        station.evaluate("window.dispatchEvent(new Event('offline'))")
        station.wait_for_function(
            "(index) => window.starlineSockets[index].readyState >= WebSocket.CLOSING",
            arg=previous,
            polling=100,
        )

    def restore_live_connection(previous):
        station.bring_to_front()
        station.context.set_offline(False)
        # Repeated offline emulation can leave Chromium unable to finish a
        # request after navigator.onLine is already true. Clearing it lets
        # the app verify the session and open its own socket.
        browser = station.context.new_cdp_session(station)
        browser.send("Network.disable")
        browser.detach()
        station.wait_for_function("navigator.onLine === true", polling=100)
        station.wait_for_function("document.visibilityState === 'visible'", polling=100)
        station.wait_for_function(
            """async () => {
                try {
                    const response = await fetch('/api/me', {credentials: 'same-origin'});
                    window.starlineRecovery.me = response.status;
                    return response.ok;
                } catch (error) {
                    window.starlineRecovery.me = String(error);
                    return false;
                }
            }""",
            polling=200,
        )
        station.evaluate("window.dispatchEvent(new Event('online'))")
        try:
            station.wait_for_function(
                "(index) => window.starlineSockets.slice(index + 1).some(s => s.readyState === WebSocket.OPEN)",
                arg=previous,
                polling=100,
            )
        except Exception:
            print(
                "Starline recovery diagnostic:",
                station.evaluate(
                    """() => ({
                    hidden: document.hidden,
                    online: navigator.onLine,
                    events: window.starlineRecovery,
                    sockets: window.starlineSockets.map(socket => socket.readyState),
                    closes: window.starlineRecovery.closes,
                    me: window.starlineRecovery.me,
                })"""
                ),
                flush=True,
            )
            raise
        station.wait_for_function(
            "(index) => window.starlineSockets[index].readyState === WebSocket.CLOSED",
            arg=previous,
            polling=100,
        )

    if live:
        for cycle in range(3):
            previous = latest_open_socket()
            drop_live_connection(previous)
            if cycle == 0:
                press(b, "发布施工位置")
                expect(b.get_by_text("施工位置 · bridge_2")).to_be_visible()
                expect(a.get_by_text("施工位置 ·", exact=False)).to_have_count(0)
            restore_live_connection(previous)
            see(22)
            expect(a.get_by_text("施工位置 · bridge_2")).to_be_visible()
        print(
            "Starline live S03: three consecutive WebSocket recoveries passed",
            flush=True,
        )
    else:
        closed_offline = disconnect(station, connection.value)
        press(b, "发布施工位置")
        expect(b.get_by_text("施工位置 · bridge_2")).to_be_visible()
        expect(a.get_by_text("施工位置 ·", exact=False)).to_have_count(0)
        with station.expect_websocket(predicate=lambda ws: "/api/ws/saves/" in ws.url):
            station.context.set_offline(False)
            station.wait_for_function("navigator.onLine === true", polling=100)
            station.evaluate("window.dispatchEvent(new Event('online'))")
        if not closed_offline:
            deadline = monotonic() + 5
            while not connection.value.is_closed() and monotonic() < deadline:
                station.wait_for_timeout(25)
        assert connection.value.is_closed(), "the original WebSocket did not close"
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
    viewport = station.viewport_size
    if viewport and viewport["width"] > 390:
        station.set_viewport_size({"width": 390, "height": 844})
    assert a.bounding_box()["width"] <= 390
    assert a.evaluate("(panel) => panel.scrollWidth <= panel.clientWidth")
    if viewport and viewport["width"] > 390:
        station.set_viewport_size(viewport)
    if recovery_db:
        install_with_lost_response(station, train, a, recovery_db)
    elif install:
        install(lambda: press(a, "安装已发布导轨"))
    else:
        press(a, "安装已发布导轨")
    see(23)
    if installed:
        installed(pages)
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
        if recovery_db:
            assert installed_cues == [0, 1], installed_cues
        print(f"Starline installed: A/B animation counts {installed_cues}", flush=True)
    for page, panel in ((station, a), (train, b)):
        expect(panel.get_by_text("导轨已安装，回声闸已锁定。")).to_be_visible()
        page.reload()
        expect(panel.get_by_text("导轨已安装，回声闸已锁定。")).to_be_visible()
        expect(page.locator('[data-test="save-entry"]')).to_have_attribute(
            "data-scene", "boarding"
        )
        expect(page.locator('form[data-kind="dispatch_train"]')).to_have_count(0)
    if live:
        phase("installed")
        for page, canvas in zip(pages, canvases, strict=True):
            expect(canvas).not_to_have_attribute("data-cue", re.compile(".+"))
            assert "installed" not in page.evaluate("window.starlineCues")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        print(
            "Starline live WebGL2 through version 23: "
            f"A/B peak draw calls {peak_calls}, triangles {peak_triangles}"
        )
    both_see(23)
    print(
        "Starline S03 dual Chromium: errors, stale-evidence reset, publication, real WS reconnect and installation passed"
    )


def install_with_lost_response(station, train, panel, database):
    """Let SQLite commit before dropping A's first command response."""
    save_id = urlparse(station.url).path.rsplit("/", 1)[1]
    read_url = "**/api/saves/" + save_id
    command_url = read_url + "/commands"
    requests = []
    receipts = []
    station.evaluate("window.starlineHeldVersion = 23")

    def hold_reads(route):
        route.abort("failed")

    def submit(route):
        if route.request.method != "POST":
            route.continue_()
            return
        requests.append(route.request.post_data_json)
        response = route.fetch(timeout=15000)
        assert response.ok
        payload = response.json()
        receipts.append(payload["receipt"])
        assert payload["save"]["version"] == 23
        if len(requests) == 1:
            route.abort("failed")
        else:
            assert not payload.get("audio_events")
            route.fulfill(response=response)

    station.route(read_url, hold_reads)
    station.route(command_url, submit)
    train.evaluate("(path) => window.starlineHeldRead = path", "/api/saves/" + save_id)
    try:
        # Use the same live transport for v22 and v23. A new socket would
        # restore v23 as its initial snapshot instead of playing a live cue.
        train_socket = train.wait_for_function(
            """() => {
                const index = window.starlineSockets.findLastIndex(socket => socket.readyState === WebSocket.OPEN);
                return window.starlineSocketVersions[index]?.includes(22) ? {index} : null;
            }""",
            polling=100,
        ).json_value()["index"]
        panel.get_by_role("button", name="安装已发布导轨", exact=True).click()
        retry = station.get_by_role("button", name="手动确认原请求（相同 UUID 与参数）")
        expect(retry).to_be_enabled(timeout=20_000)
        train.wait_for_function(
            "(index) => window.starlineSocketVersions[index].includes(23)",
            arg=train_socket,
            polling=100,
        )
        expect(train.locator(".station-status")).to_have_attribute(
            "data-survey-phase", "installed", timeout=20_000
        )
        train.wait_for_function(
            "() => window.starlineCues.includes('installed')", polling=100
        )
        expect(station.locator(".station-status")).to_have_attribute(
            "data-survey-phase", "published"
        )
        assert len(receipts) == 1 and receipts[0]["duplicate"] is False
        retry.click()
        expect(station.get_by_text("服务器已确认原操作。")).to_be_visible(
            timeout=20_000
        )
        assert len(receipts) == 2 and receipts[1]["duplicate"] is True
        assert requests[0] == requests[1]
        for receipt in receipts:
            assert receipt["accepted_version"] == 23
            assert receipt["request_id"] == requests[0]["request_id"]
        repo = SQLiteRepository(database)
        try:
            save = repo.get_save(save_id)
            assert save is not None and save.version == 23
            matching = [
                receipt
                for receipt in save.receipts
                if str(receipt.request_id) == requests[0]["request_id"]
            ]
            assert len(matching) == 1 and matching[0].accepted_version == 23
        finally:
            repo.close()
    finally:
        train.evaluate("delete window.starlineHeldRead")
        station.unroute(read_url, hold_reads)
        station.unroute(command_url, submit)
        station.evaluate("delete window.starlineHeldVersion")
    print(
        "Starline lost install response: B received WS v23 and played installed; "
        "original UUID, duplicate receipt, one SQLite commit"
    )


if __name__ == "__main__":
    if "--lost-install-response" in sys.argv:
        serve(
            lambda root, api, ui: play_live(root, api, ui, lose_install_response=True),
            "1.2.0",
            story="starline",
        )
    else:
        serve(play_live if "--3d" in sys.argv else play, "1.2.0", story="starline")
