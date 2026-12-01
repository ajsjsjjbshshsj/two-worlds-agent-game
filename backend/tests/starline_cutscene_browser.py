"""Play the versioned cutscene on two authenticated SQLite-backed Game pages."""

import sys
from urllib.parse import urlparse

from playwright.sync_api import expect

from tests.lighthouse_signal_browser import game_pages, serve
from tests.starline_survey_browser import exercise_survey


OBSERVE = """(() => {
  window.cutsceneCheck = {playing: 0, ended: 0, audio: 0, captions: [], elements: []};
  const captures = window.cutsceneCheck;
  document.addEventListener('playing', ({target}) => {
    if (!target.closest('[data-cutscene]')) return;
    captures.elements.push(target);
    if (target.tagName === 'VIDEO') captures.playing++;
    if (target.tagName === 'AUDIO') captures.audio++;
  }, true);
  document.addEventListener('ended', ({target}) => {
    if (target.tagName === 'VIDEO' && target.closest('[data-cutscene]')) captures.ended++;
  }, true);
  new MutationObserver(() => {
    const text = document.querySelector('[data-cutscene-caption]')?.textContent.trim();
    if (text && !captures.captions.includes(text)) captures.captions.push(text);
  }).observe(document, {subtree: true, childList: true, characterData: true});
})();"""


def exercise(root, api, ui):
    interrupt = "--interrupt" in sys.argv
    with game_pages(
        root, api, ui, "1.2.0", story="starline", mobile=True, init_script=OBSERVE
    ) as (pages, both_see):
        a, b = pages
        for page in pages:
            page.emulate_media(reduced_motion="no-preference")
        b.emulate_media(reduced_motion="reduce")

        def check_install(press):
            save_id = urlparse(a.url).path.rsplit("/", 1)[1]
            save_url = f"**/api/saves/{save_id}"
            asset = f"{api}/api/saves/{save_id}/media/rail_connection"
            # Isolate v23 delivery to B's live socket, so HTTP compensation
            # cannot win this particular playback assertion.
            b.route(save_url, lambda route: route.abort())
            try:
                press()
                a_player = a.locator('[data-cutscene="boarding_a_rail_connection"]')
                b_player = b.locator('[data-cutscene="boarding_b_station_ambience"]')
                a.wait_for_function("cutsceneCheck.playing === 1", polling=50)
                if not interrupt:
                    a_player.get_by_role("button", name="播放演出声音").click()
                    a.wait_for_function("cutsceneCheck.audio === 1", polling=50)
                expect(b_player.get_by_role("img")).to_be_visible()
                poster = b.wait_for_function(
                    """() => {
                      const image = document.querySelector('[data-cutscene] img');
                      return image?.src.startsWith('blob:') && image.naturalWidth > 0 && image.src;
                    }""",
                    polling=50,
                ).json_value()
                expect(b_player.locator("video")).to_have_count(0)
                expect(
                    b_player.get_by_role("button", name="播放演出声音")
                ).to_have_count(0)
                if interrupt:
                    a.context.set_offline(True)
                    a.wait_for_function("navigator.onLine === false", polling=50)
                    a.evaluate("window.dispatchEvent(new Event('offline'))")
                    expect(a_player).to_have_count(0)
                    assert a.evaluate(
                        "cutsceneCheck.elements.every(el => el.paused && !el.hasAttribute('src'))"
                    )
                    a.context.set_offline(False)
                    a.wait_for_function("navigator.onLine === true", polling=50)
                    a.evaluate("window.dispatchEvent(new Event('online'))")
                    with a.expect_response(
                        lambda response: (
                            response.request.method == "GET"
                            and response.url.endswith(f"/api/saves/{save_id}")
                        )
                    ) as restored:
                        a.reload()
                    assert restored.value.ok
                    assert a.evaluate("cutsceneCheck.playing") == 0
                else:
                    a.wait_for_function("cutsceneCheck.ended === 1", polling=50)
                    expect(a_player).to_have_count(0)
                    assert a.evaluate(
                        "cutsceneCheck.elements.every(el => el.paused && !el.hasAttribute('src'))"
                    )
                    assert a.evaluate("cutsceneCheck.captions") == [
                        "导轨完成接合。",
                        "双方可以继续下一步。",
                    ]
                assert b.request.get(asset).status == 404
                assert a.request.get(asset).ok
                b_player.get_by_role("button", name="继续游戏").click()
                expect(b_player).to_have_count(0)
                assert b.evaluate(
                    "async url => await fetch(url).then(() => false, () => true)",
                    poster,
                )
                both_see(23)
            finally:
                b.unroute(save_url)

        exercise_survey(pages, both_see, install=check_install)
        for page in pages:
            expect(page.locator("[data-cutscene]")).to_have_count(0)
            assert page.evaluate("cutsceneCheck.playing") == 0
        print(
            "Starline cutscene: "
            + (
                "offline interruption and restore"
                if interrupt
                else "video, audio and synced captions"
            )
            + ", B static, private audio denied to B, both v23 and no replay after reload",
            flush=True,
        )


if __name__ == "__main__":
    serve(exercise, "1.2.0", story="starline")
