"""Play Starline S02 and S03 with separate Chromium sessions and SQLite."""

from time import monotonic

from playwright.sync_api import expect

from tests.lighthouse_signal_browser import game_pages, serve
from tests.lighthouse_tide_browser import choose


def play(root, api, ui):
    with game_pages(root, api, ui, "1.2.0", story="starline", mobile=True) as (
        pages,
        both_see,
    ):
        station, train = pages
        a = station.get_by_role("region", name="断轨定位")
        b = train.get_by_role("region", name="断轨定位")

        def press(panel, text):
            panel.get_by_role("button", name=text, exact=True).click()

        expect(b.get_by_role("button", name="开启测量批次")).to_have_count(0)
        for version, page in enumerate(pages, 1):
            page.locator('form[data-kind="inspect"] button').click()
            both_see(version)
        choose(station, "set_echo_gate", "position", "east")
        both_see(3)
        power = train.locator('form[data-kind="allocate_power"]')
        power.locator('select[name="sonar"]').select_option(label="true")
        power.get_by_role("button").click()
        both_see(4)
        press(station, "朝候车厅展开")
        both_see(5)
        press(train, "采集回声轮廓")
        both_see(6)

        # Exercise a near-first batch, unsuitable marker, unreadable near aim,
        # and a recovery from an accepted far sample with no intersection.
        press(b, "开启测量批次")
        both_see(7)
        press(b, "近端反光")
        expect(train.get_by_text("近端反光使读数不可用", exact=False)).to_be_visible()
        both_see(7)
        press(b, "近端锚点")
        both_see(8)
        expect(b.get_by_text("近端候选", exact=False)).to_be_visible()
        expect(a.get_by_text("bridge_1", exact=False)).to_have_count(0)
        press(a, "候车窗反光点")
        expect(station.get_by_text("该标记不适合作参照", exact=False)).to_be_visible()
        both_see(8)
        a.get_by_role("button", name="主桥标钉").press("Enter")
        both_see(9)
        expect(b.get_by_text("近端候选", exact=False)).to_be_visible()
        expect(b.get_by_text("维修图", exact=False)).to_have_count(0)
        press(b, "远端边缘")
        both_see(10)
        press(b, "复核双参照")
        expect(train.get_by_text("两份测量没有交集", exact=False)).to_be_visible()
        both_see(10)
        press(b, "重开测量批次")
        both_see(11)
        press(b, "近端锚点")
        both_see(12)
        press(b, "桥侧锚点")
        both_see(13)
        press(b, "复核双参照")
        both_see(14)
        expect(a.get_by_text("定位已复核", exact=False)).to_be_visible()
        expect(a.get_by_text("施工位置 ·", exact=False)).to_have_count(0)

        choose(station, "set_echo_gate", "position", "west")
        both_see(15)
        expect(b.get_by_role("button", name="发布施工位置")).to_have_count(0)
        expect(b.get_by_text("近端候选", exact=False)).to_have_count(0)
        choose(station, "set_echo_gate", "position", "east")
        both_see(16)
        press(a, "主桥标钉")
        both_see(17)
        press(b, "开启测量批次")
        both_see(18)
        press(b, "近端锚点")
        both_see(19)
        press(b, "桥侧锚点")
        both_see(20)
        press(b, "复核双参照")
        both_see(21)

        with station.expect_websocket(
            predicate=lambda ws: "/api/ws/saves/" in ws.url
        ) as connection:
            station.reload()
        old = connection.value
        both_see(21)
        time_origin = station.evaluate("performance.timeOrigin")
        # Chromium can emit socketerror before close when network is disabled.
        closed = []
        old.on("close", lambda _: closed.append(True))
        station.context.set_offline(True)
        deadline = monotonic() + 8
        while not closed and monotonic() < deadline:
            station.wait_for_timeout(25)
        assert closed and old.is_closed()
        press(b, "发布施工位置")
        expect(b.get_by_text("施工位置 · bridge_2")).to_be_visible()
        expect(a.get_by_text("施工位置 ·", exact=False)).to_have_count(0)
        with station.expect_websocket(predicate=lambda ws: "/api/ws/saves/" in ws.url):
            station.context.set_offline(False)
        both_see(22)
        assert station.evaluate("performance.timeOrigin") == time_origin
        expect(a.get_by_text("施工位置 · bridge_2")).to_be_visible()
        assert a.bounding_box()["width"] <= 390
        assert a.evaluate("(panel) => panel.scrollWidth <= panel.clientWidth")
        press(a, "安装已发布导轨")
        both_see(23)
        for page, panel in ((station, a), (train, b)):
            expect(panel.get_by_text("导轨已安装，回声闸已锁定。")).to_be_visible()
            page.reload()
            expect(panel.get_by_text("导轨已安装，回声闸已锁定。")).to_be_visible()
            expect(page.locator('[data-test="save-entry"]')).to_contain_text("boarding")
            expect(page.locator('form[data-kind="dispatch_train"]')).to_have_count(0)
        both_see(23)
    print(
        "Starline S03 dual Chromium: errors, stale-evidence reset, publication, real WS reconnect and installation passed"
    )


if __name__ == "__main__":
    serve(play, "1.2.0", story="starline")
