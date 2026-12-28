"""Isolated two-player L03-L05 and both endings with real Chromium and SQLite."""

from playwright.sync_api import expect

from tests.lighthouse_signal_browser import complete_signal, game_pages, serve


def choose(page, kind, name, value):
    form = page.locator(f'form[data-kind="{kind}"]')
    control = form.locator(f'select[name="{name}"]')
    option = control.locator(f'option[data-choice="{value}"]')
    expect(option).to_have_count(1)
    control.select_option(value=option.get_attribute("value"))
    form.get_by_role("button").click()


def button(page, label):
    page.get_by_role("button", name=label, exact=True).click()


def play(
    root,
    api,
    ui,
    *,
    decorate=None,
    init_script=None,
    rejected=None,
    open_game=game_pages,
    endings=("guide_now", "wait_tide"),
):
    for ending in endings:
        with open_game(
            root, api, ui, "1.2.0", mobile=True, init_script=init_script
        ) as (pages, both_see):
            a, b = pages
            if decorate:
                both_see = decorate(pages, both_see, ending, api)
            complete_signal(pages, both_see, rejected=rejected)
            choose(b, "route_power", "target", "tower")
            both_see(12)
            choose(a, "inspect", "target", "clock_gears")
            both_see(13)
            expect(b.get_by_text("负载有波动", exact=False)).to_be_visible()
            button(b, "选择稳流")
            both_see(14)
            expect(a.get_by_text("擦痕不是基准", exact=False)).to_be_visible()
            expect(b.get_by_text("擦痕不是基准", exact=False)).to_have_count(0)
            if rejected:
                rejected(a, lambda: button(a, "复位到擦痕"), "CLOCK_ALIGNMENT_WRONG")
            else:
                button(a, "复位到擦痕")
                expect(a.get_by_text("复位位置不对", exact=False)).to_be_visible()
            both_see(14)
            button(a, "复位到静止刻线")
            both_see(15)
            choose(a, "repair_clock", "mode", "steady")
            both_see(16)
            button(a, "读取完整潮刻册")
            both_see(17)
            button(a, "提交潮汐范围")
            both_see(18)
            expect(a.get_by_text("已提交的潮汐范围", exact=False)).to_be_visible()
            expect(b.get_by_text("搭档已提交潮汐证据。")).to_be_visible()
            expect(b.get_by_text("已提交的潮汐范围", exact=False)).to_have_count(0)
            button(b, "外缘扫描")
            both_see(19)
            if rejected:
                rejected(b, lambda: button(b, "定向复扫"), "TIDE_NO_OVERLAP")
            else:
                button(b, "定向复扫")
                expect(
                    b.get_by_text("两份证据没有重合窗口", exact=False)
                ).to_be_visible()
            both_see(19)
            button(b, "沿岸细扫")
            both_see(20)
            expect(a.get_by_text("沿岸细扫", exact=False)).to_have_count(0)
            button(b, "定向复扫")
            both_see(21)
            expect(b.get_by_role("button", name="确认航路", exact=True)).to_be_enabled()
            choose(b, "route_power", "target", "shore")
            both_see(22)
            expect(b.get_by_role("button", name="确认航路", exact=True)).to_have_count(
                0
            )
            expect(a.get_by_text("已提交的潮汐范围", exact=False)).to_be_visible()
            a.reload()
            b.reload()
            both_see(22)
            expect(b.get_by_text("恢复供电后，请重新扫描", exact=False)).to_be_visible()
            choose(b, "route_power", "target", "tower")
            both_see(23)
            button(b, "沿岸细扫")
            both_see(24)
            button(b, "定向复扫")
            both_see(25)
            button(b, "确认航路")
            both_see(26)
            for version, page in enumerate(pages, 27):
                choose(page, "vote_ending", "choice", ending)
                both_see(version)
            for page in pages:
                expect(page.locator('[data-test="save-entry"]')).to_have_attribute(
                    "data-scene", "completed"
                )
                page.reload()
                expect(page.locator('[data-test="save-entry"]')).to_have_attribute(
                    "data-scene", "completed"
                )
                summary = (
                    "双方选择立即引航"
                    if ending == "guide_now"
                    else "双方选择等待下一次潮汐"
                )
                expect(
                    page.get_by_role("heading", name="共同回顾").locator(
                        "xpath=following-sibling::p[1]"
                    )
                ).to_contain_text(summary)
                expect(
                    page.get_by_role("button", name="确认航路", exact=True)
                ).to_have_count(0)
            both_see(28)
        print(
            f"L05 dual Chromium {ending}: mobile viewport and desktop, version 28 with retries and outage"
        )


if __name__ == "__main__":
    serve(play, "1.2.0")
