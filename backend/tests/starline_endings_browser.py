"""Play Starline 1.2.0 from S02 through both shared endings.

From backend:
    uv run --locked python -m tests.starline_endings_browser --storage sqlite
    MONGO_URI=... uv run --locked python -m tests.starline_endings_browser --storage mongo

The script uses two browser contexts, the real API and the selected database.
It does not write a completed save directly.
"""

import argparse
import os
from urllib.parse import urlparse
from uuid import uuid4

from playwright.sync_api import expect

from tests.lighthouse_signal_browser import (
    disconnect,
    game_pages,
    serve,
    show_game_section,
)
from tests.starline_survey_browser import exercise_survey
from twoworlds.storage.sqlite import SQLiteRepository


def submit(page, kind, name=None, label=None):
    form = page.locator(f'form[data-kind="{kind}"]')
    expect(form).to_have_count(1)
    if name is not None:
        form.locator(f'select[name="{name}"]').select_option(label=label)
    form.get_by_role("button").click()


def rejected(page, code, message, action):
    with page.expect_response(
        lambda response: (
            response.request.method == "POST" and response.url.endswith("/commands")
        )
    ) as captured:
        action()
    response = captured.value
    assert not response.ok and response.json()["error"]["code"] == code
    expect(
        page.get_by_text(message, exact=False)
        .or_(page.get_by_text("服务器明确拒绝了这次操作。", exact=False))
        .first
    ).to_be_visible()


def power(page, engine, sonar, lamp):
    form = page.locator('form[data-kind="allocate_power"]')
    expect(form).to_have_count(1)
    form.locator('select[name="engine"]').select_option(label=engine)
    form.locator('select[name="sonar"]').select_option(label=sonar)
    form.locator('select[name="lamp"]').select_option(label=lamp)
    form.get_by_role("button").click()


def vote(page, label):
    submit(page, "vote_ending", "choice", label)


def finish(pages, both_see, ending, *, thorough, api):
    station, train = pages
    labels = {"rescue_detour": "绕行救援", "return_station": "直接归站"}
    chosen = labels[ending]
    other = labels["return_station" if ending == "rescue_detour" else "rescue_detour"]
    for page in pages:
        expect(page.get_by_text("试玩到此结束")).to_have_count(0)
        expect(page.get_by_text("导轨已经装好", exact=False)).to_be_visible()
        expect(page.locator('form[data-kind="dispatch_train"]')).to_have_count(0)
    expect(station.locator('form[data-kind="allocate_power"]')).to_have_count(0)
    expect(station.locator('form[data-kind="confirm_signal"]')).to_have_count(0)
    expect(train.locator('form[data-kind="set_platform"]')).to_have_count(0)

    if thorough:
        rejected(
            train,
            "POWER_BUDGET_EXCEEDED",
            "设备总功率超过预算",
            lambda: power(train, "开启", "开启", "开启"),
        )
        both_see(23)
    power(train, "开启", "关闭", "开启")
    both_see(24)
    submit(train, "confirm_signal")
    both_see(25)
    show_game_section(station, "设备")
    expect(
        station.locator("#pane-devices").get_by_text("已确认蓝色双闪", exact=False)
    ).to_be_visible()
    show_game_section(station, "行动")
    expect(train.get_by_text("站台检修记录")).to_have_count(0)
    expect(station.get_by_text("列车功率板")).to_have_count(0)

    if thorough:
        submit(station, "set_platform", "track", "一号轨")
        both_see(26)
        rejected(
            train,
            "WRONG_TRACK",
            "当前轨道与已确认信号不符",
            lambda: submit(train, "dispatch_train"),
        )
        both_see(26)
        version = 27
    else:
        version = 26
    submit(station, "set_platform", "track", "二号轨")
    both_see(version)
    expect(station.locator('form[data-kind="dispatch_train"]')).to_have_count(0)
    submit(train, "dispatch_train")
    version += 1
    both_see(version)
    for page in pages:
        expect(page.locator('[data-test="save-entry"]')).to_have_attribute(
            "data-scene", "decision"
        )
        expect(page.get_by_text("列车已经进站", exact=False)).to_be_visible()

    if thorough:
        for page in pages:
            page.reload()
        both_see(version)
        with station.expect_websocket(
            predicate=lambda ws: "/api/ws/saves/" in ws.url
        ) as connection:
            station.reload()
        both_see(version)
        closed = disconnect(station, connection.value)
        with station.expect_websocket(predicate=lambda ws: "/api/ws/saves/" in ws.url):
            station.context.set_offline(False)
            station.wait_for_function("navigator.onLine === true", polling=100)
            station.evaluate("window.dispatchEvent(new Event('online'))")
        if not closed:
            station.wait_for_timeout(1000)
        both_see(version)
        vote(station, chosen)
        version += 1
        both_see(version)
        expect(station.get_by_text("已完成，共同结局已确认")).to_have_count(0)
        vote(train, other)
        version += 1
        both_see(version)
        for page in pages:
            expect(page.locator('[data-test="save-entry"]')).to_have_attribute(
                "data-scene", "decision"
            )
        vote(train, chosen)
        version += 1
    else:
        vote(station, chosen)
        version += 1
        both_see(version)
        expect(train.get_by_text("已完成，共同结局已确认")).to_have_count(0)
        vote(train, chosen)
        version += 1

    both_see(version)
    summary = "绕行救援" if ending == "rescue_detour" else "直接归站"
    for page in pages:
        expect(page.locator('[data-test="save-entry"]')).to_have_attribute(
            "data-scene", "completed"
        )
        expect(page.get_by_text("已完成，共同结局已确认")).to_be_visible()
        expect(page.get_by_role("heading", name="共同回顾")).to_be_visible()
        expect(
            page.locator("#pane-journal").get_by_text(summary, exact=False)
        ).to_be_visible()
        expect(page.get_by_text("末班列车已完成接车。").first).to_be_visible()
        expect(page.locator("form.game-action")).to_have_count(0)
        page.reload()
        expect(page.get_by_text("已完成，共同结局已确认")).to_be_visible()
        expect(
            page.locator("#pane-journal").get_by_text(summary, exact=False)
        ).to_be_visible()
    expect(train.get_by_text("站台检修记录")).to_have_count(0)
    expect(station.get_by_text("列车功率板")).to_have_count(0)

    save_id = urlparse(station.url).path.rsplit("/", 1)[1]
    refused = station.evaluate(
        """async ({ api, saveId, version }) => {
            const response = await fetch(`${api}/api/saves/${saveId}/commands`, {
                method: 'POST',
                credentials: 'include',
                headers: {'content-type': 'application/json'},
                body: JSON.stringify({
                    request_id: crypto.randomUUID(),
                    expected_version: version,
                    kind: 'vote_ending',
                    args: {choice: 'return_station'},
                }),
            });
            const body = await response.json();
            return {status: response.status, code: body.error && body.error.code};
        }""",
        {"api": api, "saveId": save_id, "version": version},
    )
    assert refused == {"status": 422, "code": "SAVE_COMPLETED"}
    return save_id, version


FINISHED = []


def play(root, api, ui):
    finished = []
    for ending, thorough in (("rescue_detour", True), ("return_station", False)):
        with game_pages(root, api, ui, "1.2.0", story="starline", mobile=True) as (
            pages,
            both_see,
        ):
            exercise_survey(pages, both_see)
            finished.append(
                (ending, *finish(pages, both_see, ending, thorough=thorough, api=api))
            )
    database = root / "recovery.sqlite"
    if database.exists():
        repo = SQLiteRepository(database)
        try:
            for ending, save_id, version in finished:
                save = repo.get_save(save_id)
                assert save is not None and save.version == version
                assert save.state.scene_id == "completed"
                assert save.state.completed is True
                assert save.state.ending_id == ending
                assert save.state.puzzles.s02.verified is not None
                assert save.state.puzzles.s03.installed is not None
                milestones = [step.kind for step in save.public_history.milestones]
                assert "signal_confirmed" in milestones
                assert "train_dispatched" in milestones
                assert any(
                    step.kind == "game_completed" and step.subject_id == ending
                    for step in save.public_history.milestones
                )
        finally:
            repo.close()
        print("Starline endings persisted in SQLite", flush=True)
    FINISHED[:] = finished
    return finished


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--storage", choices=("sqlite", "mongo"), default="sqlite")
    args = parser.parse_args()
    if args.storage == "sqlite":
        serve(play, "1.2.0", story="starline")
        assert {item[0] for item in FINISHED} == {"rescue_detour", "return_station"}
        print("Starline 1.2.0 SQLite endings: rescue_detour and return_station passed")
    else:
        from pymongo import MongoClient

        uri = os.environ["MONGO_URI"]
        name = "tw_starline_endings_" + uuid4().hex
        with MongoClient(uri, serverSelectionTimeoutMS=5000) as client:
            client.admin.command("ping")
            assert name not in client.list_database_names()
            try:
                serve(play, "1.2.0", story="starline", mongo=(uri, name))
                assert {item[0] for item in FINISHED} == {
                    "rescue_detour",
                    "return_station",
                }
                for ending, save_id, version in FINISHED:
                    document = client[name].saves.find_one({"_id": save_id})
                    assert document is not None
                    assert document["version"] == version
                    assert document["state"]["scene_id"] == "completed"
                    assert document["state"]["completed"] is True
                    assert document["state"]["ending_id"] == ending
                    assert document["script_version"] == "1.2.0"
            finally:
                client.drop_database(name)
                assert name not in client.list_database_names()
        print("Starline 1.2.0 MongoDB endings: rescue_detour and return_station passed")
