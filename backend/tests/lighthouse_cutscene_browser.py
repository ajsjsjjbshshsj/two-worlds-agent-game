"""Run the same dual-browser route against SQLite or an isolated Mongo database."""

import argparse
import os
from urllib.parse import urlparse
from uuid import uuid4

from playwright.sync_api import expect
from pymongo import MongoClient

from tests.lighthouse_signal_browser import serve
from tests.lighthouse_tide_browser import play


OBSERVE = """(() => {
  const recorded = window.cutsceneCheck = { captions: [], playing: 0, audio: 0, ended: 0 };
  const fetch = window.fetch.bind(window);
  window.fetch = (input, init) => {
    if (init?.method !== 'GET' || new URL(input, location.href).pathname !== recorded.heldRead)
      return fetch(input, init);
    // Reserve these assertions for the real WS delivery. A held compensation
    // remains pending until the application aborts it as part of normal cleanup.
    return new Promise((_, reject) => {
      const signal = init.signal;
      if (signal.aborted) reject(signal.reason);
      else signal.addEventListener('abort', () => reject(signal.reason), { once: true });
    });
  };
  const capture = ({target}) => {
    if (!target.closest('[data-shot]')) return;
    if (target.tagName === 'VIDEO') {
      recorded.playing++;
      recorded.lastVideo = target;
      if (target.closest('[data-shot]').dataset.shot === recorded.pauseFor) target.pause();
    }
    if (target.tagName === 'AUDIO') recorded.audio++;
  };
  document.addEventListener('playing', capture, true);
  document.addEventListener('ended', ({target}) => {
    if (target.tagName === 'VIDEO' && target.closest('[data-shot]')) recorded.ended++;
  }, true);
  new MutationObserver(() => {
    const text = document.querySelector('[data-cutscene-caption]')?.textContent.trim();
    if (text && !recorded.captions.includes(text)) recorded.captions.push(text);
  }).observe(document, {subtree: true, childList: true, characterData: true});
})();"""


def verify_candidate_shot(panel, expected):
    video = panel.locator("video")
    expect(video).to_have_count(1)
    video.evaluate(
        "video => new Promise(resolve => video.requestVideoFrameCallback(resolve))"
    )
    assert video.evaluate("v => [v.videoWidth, v.videoHeight]") == [1280, 720]
    source = urlparse(video.evaluate("v => v.currentSrc")).path.rsplit("/", 1)[-1]
    assert source in {f"{expected}.mp4", f"{expected}.webm"}, source
    panel.get_by_role("button", name="跳过演出").click()
    expect(panel).to_have_count(0)


def decorate(
    pages, both_see, ending, api, *, verify=verify_candidate_shot, both_dynamic=False
):
    a, b = pages
    saved = a.url
    save_id = urlparse(saved).path.rsplit("/", 1)[1]
    ending_seen = False
    checked = set()
    candidates = os.environ.get("VITE_CINEMATIC_CANDIDATES") == "1"
    video_url = "**/lighthouse-study.webm*"
    injected_failures = []

    def hold_reads(active):
        for page in pages:
            page.evaluate(
                "path => window.cutsceneCheck.heldRead = path",
                f"/api/saves/{save_id}" if active else None,
            )

    for page in pages:
        page.emulate_media(reduced_motion="no-preference")
    if not both_dynamic:
        b.emulate_media(reduced_motion="reduce")
    hold_reads(True)

    def shot(page, identifier):
        panel = page.locator(f'[data-shot="{identifier}"]')
        expect(panel).to_be_visible()
        return panel

    def dismiss(panel):
        panel.get_by_role("button", name="继续游戏").click()
        expect(panel).to_have_count(0)

    def media(page, asset):
        return page.request.get(f"{api}/api/saves/{save_id}/media/{asset}")

    def no_cutscene(page):
        expect(page.locator("[data-shot]")).to_have_count(0)

    def current(version):
        nonlocal ending_seen
        both_see(version)
        if version in checked and version != 28:
            if version == 19:
                no_cutscene(b)
            return
        checked.add(version)
        if version == 5:
            dismiss(shot(a, "l03_light_a"))
            dismiss(shot(b, "l03_light_b"))
            expect(b.locator('[data-performance="beam-focus"]')).to_have_count(0)
        if version == 7:
            dismiss(shot(b, "l03_contrast_b"))
        if version in (8, 9, 10):
            phase = {8: "open", 9: "responded", 10: "verified"}[version]
            for page, role in ((a, "a"), (b, "b")):
                panel = shot(page, f"l03_{phase}_{role}")
                expect(panel).not_to_contain_text("短、长")
                dismiss(panel)
        if version == 11:
            keeper = shot(a, "a_signal_locked")
            observer = shot(b, "b_signal_locked")
            if both_dynamic:
                verify(observer, "signal_lock")
            else:
                expect(observer.locator("video")).to_have_count(0)
                expect(observer.get_by_role("img")).to_be_visible()
                dismiss(observer)
            if candidates:
                verify(keeper, "signal_lock")
            elif ending == "guide_now":
                a.wait_for_function(
                    "cutsceneCheck.captions.includes('灯塔与观测端已建立联络。') && "
                    "cutsceneCheck.captions.includes('可继续与搭档协作。')",
                    polling=50,
                )
                a.wait_for_function("cutsceneCheck.ended === 1", polling=50)
                expect(keeper).to_have_count(0)
            else:
                keeper.get_by_role("button", name="跳过演出").click()
                expect(keeper).to_have_count(0)
        if version == 18:
            panel = shot(a, "l05_range_a")
            expect(panel).not_to_contain_text("早段")
            no_cutscene(b)
            assert media(a, "clock_running").ok
            assert media(b, "clock_running").status == 404
            dismiss(panel)
        if version in (19, 20, 24):
            panel = shot(b, "l05_scan_b")
            no_cutscene(a)
            if version == 19:
                assert media(b, "scan_ready").ok
                assert media(a, "scan_ready").status == 404
                panel.get_by_role("button", name="播放演出声音").click()
                b.wait_for_function("cutsceneCheck.audio === 1", polling=50)
            if version != 24:
                dismiss(panel)
        if version == 21:
            shot(b, "l05_verify_b")
        if version == 22:
            no_cutscene(b)
            hold_reads(False)  # The shared route reloads both pages at v22.
        if version == 23:
            for page in pages:
                no_cutscene(page)
                assert page.evaluate("cutsceneCheck.playing") == 0
            hold_reads(True)
        if version == 25:
            dismiss(shot(b, "l05_scan_b"))
            dismiss(shot(b, "l05_verify_b"))
            b.emulate_media(reduced_motion="no-preference")
            if not both_dynamic:
                b.on(
                    "requestfailed",
                    lambda request: (
                        injected_failures.append(request.failure)
                        if request.resource_type == "media"
                        and "lighthouse-study.webm" in request.url
                        else None
                    ),
                )
                b.route(video_url, lambda route: route.abort())
            a.evaluate("cutsceneCheck.pauseFor = 'a_decision_ambience'")
        if version == 26:
            a.wait_for_function("cutsceneCheck.playing === 1", polling=50)
            keeper = shot(a, "a_decision_ambience")
            observer = shot(b, "b_decision_ambience")
            if both_dynamic:
                video = observer.locator("video")
                expect(video).to_have_count(1)
                assert (
                    video.evaluate("""video => new Promise((resolve, reject) => {
                        const timer = setTimeout(() => reject(new Error('no decoded study frame')), 5000);
                        video.requestVideoFrameCallback(() => {
                            clearTimeout(timer);
                            resolve(video.videoWidth);
                        });
                    })""")
                    > 0
                )
                assert urlparse(
                    video.evaluate("video => video.currentSrc")
                ).path.endswith("/lighthouse-study.webm")
                observer.get_by_role("button", name="跳过演出").click()
                expect(observer).to_have_count(0)
                print(
                    "Lighthouse B decision: lighthouse-study.webm decoded and skipped"
                )
            else:
                expect(
                    observer.get_by_text("视频暂不可用，已显示静态画面。")
                ).to_be_visible()
                assert "net::ERR_FAILED" in injected_failures, injected_failures
                dismiss(observer)
                b.unroute(video_url)
            hold_reads(False)
            if ending == "guide_now":
                a.context.set_offline(True)
                a.wait_for_function("navigator.onLine === false", polling=50)
                a.evaluate("window.dispatchEvent(new Event('offline'))")
                expect(keeper).to_have_count(0)
                a.context.set_offline(False)
                a.wait_for_function("navigator.onLine === true", polling=50)
                a.evaluate("window.dispatchEvent(new Event('online'))")
            else:
                a.evaluate("window.dispatchEvent(new Event('pagehide'))")
                expect(keeper).to_have_count(0)
                a.evaluate("window.dispatchEvent(new Event('pageshow'))")
            assert a.evaluate(
                "cutsceneCheck.lastVideo.paused && !cutsceneCheck.lastVideo.hasAttribute('src')"
            )
            no_cutscene(a)
            expect(a.locator('form[data-kind="vote_ending"] button')).to_be_enabled()
            hold_reads(True)
        if version == 28 and not ending_seen:
            for page, role in ((a, "a"), (b, "b")):
                panel = shot(page, f"{role}_{ending}")
                expect(
                    page.locator('[data-performance="lighthouse-ending"]')
                ).to_have_count(0)
                if candidates and ending == "guide_now":
                    expect(panel.locator("video")).to_have_count(1)
                    verify(panel, "guide_ship")
                else:
                    expect(panel.get_by_role("img")).to_be_visible()
                if role == "a" and not (candidates and ending == "guide_now"):
                    page.evaluate(
                        "cutsceneCheck.lastVideo.dispatchEvent(new Event('ended'))"
                    )
                    expect(panel).to_be_visible()
            hold_reads(False)
            ending_seen = True
            if ending == "wait_tide":
                poster = a.wait_for_function(
                    """() => {
                      const image = document.querySelector('[data-shot="a_wait_tide"] img');
                      return image?.src.startsWith('blob:') && image.naturalWidth > 0 && image.src;
                    }"""
                ).json_value()
                a.get_by_role("link", name="返回书架", exact=False).click()
                a.locator('[data-test="script-card"]').filter(
                    has_text="末班星轨"
                ).locator('[data-test="start-save"]').click()
                expect(a.locator('[data-test="save-entry"]')).to_have_attribute(
                    "data-script", "starline"
                )
                assert a.url != saved
                assert a.evaluate(
                    "async url => await fetch(url).then(() => false, () => true)",
                    poster,
                )
                a.evaluate("cutsceneCheck.lastVideo.dispatchEvent(new Event('ended'))")
                no_cutscene(a)
                keeper_cookies = a.context.cookies([api])
                a.context.add_cookies(b.context.cookies([api]))
                a.goto(saved)
                expect(a.locator('[data-test="save-entry"]')).to_have_attribute(
                    "data-role", "b"
                )
                expect(a.locator('[data-test="save-entry"]')).to_have_attribute(
                    "data-scene", "completed"
                )
                no_cutscene(a)
                assert media(a, "wait_tide_a").status == 404
                assert media(a, "wait_tide_b").ok
                a.context.add_cookies(keeper_cookies)
                a.reload()
                expect(a.locator('[data-test="save-entry"]')).to_have_attribute(
                    "data-role", "a"
                )
                expect(a.locator('[data-test="save-entry"]')).to_have_attribute(
                    "data-scene", "completed"
                )
                no_cutscene(a)
        elif version == 28:
            # The shared route has reloaded both completed saves.
            for page in pages:
                no_cutscene(page)
                assert page.evaluate("cutsceneCheck.playing") == 0

    return current


def rejected(page, click, code):
    with page.expect_response(
        lambda response: (
            response.request.method == "POST" and response.url.endswith("/commands")
        )
    ) as captured:
        click()
    response = captured.value
    assert not response.ok and response.json()["error"]["code"] == code


def scenario(root, api, ui):
    play(root, api, ui, decorate=decorate, init_script=OBSERVE, rejected=rejected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--storage", choices=("sqlite", "mongo"), default="sqlite")
    if parser.parse_args().storage == "sqlite":
        serve(scenario, "1.2.0")
    else:
        uri = os.environ["MONGO_URI"]
        name = "tw_cutscene_test_" + uuid4().hex
        with MongoClient(uri, serverSelectionTimeoutMS=5000) as client:
            client.admin.command("ping")
            assert name not in client.list_database_names()
            try:
                serve(scenario, "1.2.0", mongo=(uri, name))
                # Verify the browser route actually persisted both final versions here.
                assert (
                    client[name].saves.count_documents(
                        {"script_id": "lighthouse", "version": 28}
                    )
                    == 2
                )
            finally:
                client.drop_database(name)
