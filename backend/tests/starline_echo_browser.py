"""Play Starline S02 with two isolated Chromium sessions and real SQLite."""

from time import monotonic

from playwright.sync_api import expect

from tests.lighthouse_signal_browser import disconnect, game_pages, serve
from tests.lighthouse_tide_browser import choose


def play(root, api, ui):
    with game_pages(root, api, ui, "1.1.0", story="starline", mobile=True) as (
        pages,
        both_see,
    ):
        station, train = pages
        station_panel = station.get_by_role("region", name="把回声送出去")
        train_panel = train.get_by_role("region", name="把回声送出去")
        sample = train_panel.get_by_role("button", name="采集回声轮廓")
        for version, page in enumerate(pages, 1):
            page.locator('form[data-kind="inspect"] button').click()
            both_see(version)
        choose(station, "set_echo_gate", "position", "east")
        both_see(3)
        power = train.locator('form[data-kind="allocate_power"]')
        power.locator('select[name="sonar"]').select_option(label="true")
        power.get_by_role("button").click()
        both_see(4)

        expect(train_panel.get_by_text("宽散反射：", exact=False)).to_be_visible()
        expect(train_panel.locator(".echo-profile span")).to_have_count(9)
        sample.click()
        expect(train.get_by_text("宽散反射掩盖了轨道回声", exact=False)).to_be_visible()
        both_see(4)
        station_panel.get_by_role("button", name="横置挡片").press("Enter")
        both_see(5)
        expect(train_panel.get_by_text("不可读：回波太弱", exact=False)).to_be_visible()
        sample.click()
        expect(train.get_by_text("回波不可读。请核对", exact=False)).to_be_visible()
        both_see(5)
        station_panel.get_by_role("button", name="朝候车厅展开").press("Enter")
        both_see(6)
        expect(train_panel.get_by_text("轨道窄峰：", exact=False)).to_be_visible()
        expect(station_panel.get_by_text("轨道窄峰：", exact=False)).to_have_count(0)
        expect(train_panel.get_by_text("本站检修提示", exact=False)).to_have_count(0)
        expect(train.locator("#device-echo_baffle")).to_have_count(0)

        # Get the existing live connection and then prove recovery without a reload.
        with station.expect_websocket(
            predicate=lambda ws: "/api/ws/saves/" in ws.url
        ) as existing:
            station.reload()
        old_socket = existing.value
        both_see(6)
        origin = station.evaluate("performance.timeOrigin")
        closed_offline = disconnect(station, old_socket)
        sample.click()
        expect(train_panel.get_by_text("轨道回声已复核", exact=True)).to_be_visible()
        expect(station_panel.get_by_text("轨道回声已复核", exact=True)).to_have_count(0)
        with station.expect_websocket(predicate=lambda ws: "/api/ws/saves/" in ws.url):
            station.context.set_offline(False)
            station.wait_for_function("navigator.onLine === true", polling=100)
            station.evaluate("window.dispatchEvent(new Event('online'))")
        if not closed_offline:
            deadline = monotonic() + 5
            while not old_socket.is_closed() and monotonic() < deadline:
                station.wait_for_timeout(25)
        assert old_socket.is_closed(), "the original WebSocket did not close"
        both_see(7)
        assert station.evaluate("performance.timeOrigin") == origin
        for page, panel in ((station, station_panel), (train, train_panel)):
            expect(panel.get_by_text("轨道回声已复核", exact=True)).to_be_visible()
            page.reload()
            expect(panel.get_by_text("轨道回声已复核", exact=True)).to_be_visible()
            expect(
                page.locator(
                    'form[data-kind="scan_track"], form[data-kind="install_rail"]'
                )
            ).to_have_count(0)
        both_see(7)
        expect(sample).to_have_count(0)
        expect(
            station_panel.get_by_role("button", name="朝候车厅展开")
        ).to_have_attribute("aria-pressed", "true")
    print(
        "Starline S02 dual Chromium: reflection, unreadable, correct peak, offline WS reconnect and refresh passed"
    )


if __name__ == "__main__":
    serve(play, "1.1.0", story="starline")
