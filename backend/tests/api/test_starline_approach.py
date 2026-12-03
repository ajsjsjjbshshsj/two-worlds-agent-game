"""S04/S05 acceptance through the real Save CAS on both repository adapters."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from functools import partial
from threading import Barrier, Event

import httpx
import pytest

from tests.api.test_command_restart import open_socket, snapshot
from tests.api.test_puzzle_foundation import open_game, repository as repository_fixture
from tests.api.test_starline_survey import (
    far_args,
    mark,
    measure_near,
    ready,
    references,
    survey,
)
from tests.contracts.support import Platform, command, error, ok
from tests.domain.test_starline_approach import DRIVE, OPTICS
from tests.identity_support import unique_email
from tests.restart_support import config, register, server, until
from tests.save_support import make_publications
from tests.storage.conftest import (  # noqa: F401
    mongo_database,
    mongo_repository_factory,
    sqlite_repository_factory,
)
from twoworlds.content.schema import STARLINE_APPROACH_ACTIONS, STATION_CROSSCHECK_FACT
from twoworlds.storage.mongo import MongoRepository
from twoworlds.storage.sqlite import SQLiteRepository

repository = repository_fixture


def sole_reference(view, action_kind, field):
    action = next(
        item for item in view["available_actions"] if item["kind"] == action_kind
    )
    parameter = next(item for item in action["parameters"] if item["id"] == field)
    (value,) = parameter["choices"]
    return {field: value}


def signaled(game, a, b, pair):
    save = mark(game, a, ready(game, a, b, pair), "main_pin")
    save = measure_near(game, b, save)
    save = game.accept(b, save, "take_track_sample", far_args(save))
    save = game.accept(b, save, "verify_track_samples", references(save))
    save = game.accept(
        b, save, "scan_track", {"verification_id": survey(save)["verification_id"]}
    )
    save = game.accept(a, save, "install_rail", {"segment": "bridge_2"})
    save = game.accept(b, save, "allocate_power", DRIVE)
    return game.accept(b, save, "confirm_signal")


def aligned(game, a, b, pair):
    save = game.accept(a, signaled(game, a, b, pair), "verify_station_signal", OPTICS)
    return game.accept(a, save, "set_platform", {"track": "track_2"})


def permitted(game, a, b, pair):
    save = game.accept(a, aligned(game, a, b, pair), "inspect_platform_clearance")
    save = game.accept(
        a,
        save,
        "lock_platform_alignment",
        sole_reference(save, "lock_platform_alignment", "clearance_id"),
    )
    return game.accept(
        b,
        save,
        "confirm_approach_check",
        sole_reference(game.read(b, save), "confirm_approach_check", "lock_id"),
    )


def assert_arrived(stored, previous, payload):
    approach = stored.state.puzzles.s05
    assert stored.version == previous["version"] + 1
    assert len(stored.receipts) == stored.version
    assert str(stored.receipts[-1].request_id) == payload["request_id"]
    assert (
        stored.state.scene_id == "decision"
        and stored.state.fact("train_dispatched") is True
    )
    assert approach.dispatched.accepted_version == stored.version
    assert str(approach.dispatched.permit.id) == payload["args"]["permit_id"]
    assert not approach.active_evidence()
    assert [item.id for item in approach.history if item.reason == "consumed"] == [
        approach.dispatched.permit.id
    ]
    assert (
        sum(
            item.kind == "train_dispatched" for item in stored.public_history.milestones
        )
        == 1
    )


@pytest.mark.parametrize(
    "other,winner",
    [
        ("track", 0),
        ("track", 1),
        ("power", 0),
        ("power", 1),
        ("same", 0),
        ("different", 1),
    ],
)
def test_dispatch_compare_and_swap_between_independent_clients(
    repository, published_story, monkeypatch, other, winner
):
    store, publish = published_story
    publish(identifier="starline", version="1.2.0", source_version="1.2.0")
    with closing(repository()) as setup, open_game(setup, store) as game:
        a, b, pair = game.pair()
        second_b = game.login(b)
        assert b.token != second_b.token and b.account_id == second_b.account_id
        before = permitted(game, a, b, pair)
        original = setup.get_save(before["id"]).state.puzzles.s05

    args = sole_reference(before, "dispatch_train", "permit_id")
    dispatch = command(before, "dispatch_train", args)
    changes = {
        "track": (a, command(before, "set_platform", {"track": "track_1"})),
        "power": (second_b, command(before, "allocate_power", DRIVE | {"lamp": False})),
        "same": (second_b, dispatch),
        "different": (second_b, command(before, "dispatch_train", args)),
    }
    submitted = ((b, dispatch), changes[other])
    repos = [repository(), repository()]
    started = {}
    barrier, committed = Barrier(2), Event()

    for index, repo in enumerate(repos):

        def compare(
            save_id,
            expected,
            candidate,
            *,
            index=index,
            write=repo.compare_and_swap_save,
        ):
            started[index] = expected
            # Both independent requests have read and built a candidate at the same version.
            barrier.wait(timeout=10)
            if index != winner:
                assert committed.wait(timeout=10)
            try:
                return write(save_id, expected, candidate)
            finally:
                if index == winner:
                    committed.set()

        monkeypatch.setattr(repo, "compare_and_swap_save", compare)

    with (
        open_game(repos[0], store) as left,
        open_game(repos[1], store) as right,
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        jobs = [
            pool.submit(client.post, actor, before, payload)
            for client, (actor, payload) in zip((left, right), submitted, strict=True)
        ]
        responses = [job.result(timeout=20) for job in jobs]
    assert started == {0: before["version"], 1: before["version"]}
    accepted = ok(responses[winner])["receipt"]
    assert (
        accepted["accepted_version"] == before["version"] + 1
        and not accepted["duplicate"]
    )
    if other == "same":
        assert ok(responses[1 - winner])["receipt"] == accepted | {"duplicate": True}
    else:
        error(responses[1 - winner], 409, "VERSION_CONFLICT")

    with closing(repository()) as repo, open_game(repo, store) as game:
        stored = repo.get_save(before["id"])
        loser_actor, loser_payload = submitted[1 - winner]
        if other != "same":
            assert game.receipt(loser_actor, before, loser_payload["request_id"]) == {
                "accepted": False
            }
        if winner == 0 or other in {"same", "different"}:
            assert_arrived(stored, before, submitted[winner][1])
            assert game.read(a, before)["scene_id"] == "decision"
            current = game.read(b, before)
            error(
                game.post(
                    a, current, command(current, "set_platform", {"track": "track_1"})
                ),
                422,
                "ACTION_UNAVAILABLE",
            )
            error(
                game.post(
                    b,
                    current,
                    command(current, "allocate_power", DRIVE | {"lamp": False}),
                ),
                422,
                "ACTION_UNAVAILABLE",
            )
            error(
                game.post(b, current, command(current, "dispatch_train", args)),
                422,
                "PUZZLE_COMPLETE",
            )
            assert repo.get_save(before["id"]) == stored
            return

        approach = stored.state.puzzles.s05
        assert len(stored.receipts) == stored.version == before["version"] + 1
        assert stored.state.scene_id == "boarding" and not stored.state.fact(
            "train_dispatched"
        )
        assert approach.dispatched is approach.permit is None
        assert not any(
            item.kind == "train_dispatched" for item in stored.public_history.milestones
        )
        after = game.read(b, before)
        if other == "track":
            assert approach.track_rev == original.track_rev + 1
            assert approach.lock is approach.clearance is None
            assert {record.id for record in approach.history} == {
                record.id for record in original.active_evidence()
            }
            after = game.accept(a, after, "set_platform", {"track": "track_2"})
        else:
            assert approach.drive_power_rev == original.drive_power_rev + 1
            assert (
                approach.lock == original.lock
                and approach.clearance == original.clearance
            )
            after = game.accept(b, after, "allocate_power", DRIVE)
            assert sole_reference(after, "confirm_approach_check", "lock_id") == {
                "lock_id": str(original.lock.id)
            }
        error(
            game.post(b, after, command(after, "dispatch_train", args)),
            422,
            "EVIDENCE_STALE",
        )


@pytest.mark.parametrize("backend", ["sqlite", "mongo"])
def test_approach_http_ws_and_accepted_dispatch_recover_after_process_restarts(
    tmp_path, request, backend
):
    if backend == "mongo":
        database, uri = request.getfixturevalue("mongo_database")
        mongo = (uri, database.name)
        repository = partial(MongoRepository, *mongo)
    else:
        mongo = None
        repository = partial(SQLiteRepository, tmp_path / "recovery.sqlite")
    env, address = config(tmp_path, backend, mongo, starline_survey_content=True)
    with httpx.Client(base_url=address, trust_env=False, timeout=15) as http:
        game = Platform(http, lambda: None)
        with server(tmp_path, env, address):
            a = register(http, tmp_path, unique_email(), "Station A")
            b = register(http, tmp_path, unique_email(), "Train B")
            _, _, pair = game.pair(a=a, b=b)
            save = game.accept(
                a, aligned(game, a, b, pair), "inspect_platform_clearance"
            )
            clearance = sole_reference(save, "lock_platform_alignment", "clearance_id")

        with server(tmp_path, env, address):
            # B cannot see the measurement or the A-only evidence, even on WS reconnect.
            with open_socket(address, b, save) as ws:
                train = snapshot(ws)
            assert train == game.read(b, save) and train["version"] == save["version"]
            assert clearance["clearance_id"] not in str(
                train
            ) and "轮缘实测" not in str(train)
            assert "站台检修记录" not in str(train)
            assert "轮缘实测" in str(game.read(a, save))
            save = game.accept(a, save, "lock_platform_alignment", clearance)

        with server(tmp_path, env, address):
            with open_socket(address, b, save) as ws:
                train = snapshot(ws)
            save = game.accept(
                b,
                train,
                "confirm_approach_check",
                sole_reference(train, "confirm_approach_check", "lock_id"),
            )
            permit = sole_reference(save, "dispatch_train", "permit_id")

        with server(tmp_path, env, address) as process:
            with open_socket(address, a, save) as ws:
                station = snapshot(ws)
                assert "列车接近许可已就绪" in str(station)
                assert "power_panel" not in str(station) and permit[
                    "permit_id"
                ] not in str(station)
                envelope = command(save, "dispatch_train", permit)
                (tmp_path / "hold-response").touch()
                with ThreadPoolExecutor(1) as pool:
                    lost = pool.submit(game.post, b, save, envelope)
                    until((tmp_path / "committed").exists)
                    assert not lost.done()
                    process.kill()
                    process.wait(timeout=5)
                    with pytest.raises((httpx.RemoteProtocolError, httpx.ReadError)):
                        lost.result(timeout=8)
                (tmp_path / "hold-response").unlink()

        with server(tmp_path, env, address):
            duplicate = ok(game.post(b, save, envelope))
            assert duplicate["receipt"]["duplicate"] is True
            assert duplicate["audio_events"] == []
            with closing(repository()) as repo:
                assert_arrived(repo.get_save(save["id"]), save, envelope)
            for actor in (a, b):
                view = game.read(actor, save)
                with open_socket(address, actor, save) as ws:
                    assert snapshot(ws) == view
                assert view["scene_id"] == "decision"
            assert game.receipt(b, save, envelope["request_id"])["accepted"] is True


def test_r1_arrival_and_receipt_reopen_without_fabricating_s05(
    repository, published_story, tmp_path
):
    current_store, publish_current = published_story
    legacy_store, publish_legacy = make_publications(tmp_path / "legacy")

    def legacy(document):
        document.pop("starline_approach")
        document["facts"] = [
            fact for fact in document["facts"] if fact["id"] != STATION_CROSSCHECK_FACT
        ]
        document["actions"] = [
            action
            for action in document["actions"]
            if action["kind"] not in STARLINE_APPROACH_ACTIONS
        ]
        next(
            action
            for action in document["actions"]
            if action["kind"] == "dispatch_train"
        )["parameters"] = []

    publish_legacy(
        identifier="starline", version="1.2.0", source_version="1.2.0", transform=legacy
    )
    publish_current(identifier="starline", version="1.2.0", source_version="1.2.0")
    with closing(repository()) as repo, open_game(repo, legacy_store) as game:
        a, b, pair = game.pair()
        signaled_save = signaled(game, a, b, pair)
        shared = game.accept(
            a, signaled_save, "share_clue", {"clue_id": "a_station_log"}
        )
        aligned = game.accept(a, shared, "set_platform", {"track": "track_2"})
        envelope = command(aligned, "dispatch_train")
        arrived = ok(game.post(b, aligned, envelope))["save"]
        old = repo.get_save(arrived["id"])
        assert (
            old.state.scene_id == "decision"
            and old.state.puzzles.s05.dispatched is None
        )
        assert "站台检修记录" in str(game.read(b, arrived))

    with closing(repository()) as repo, open_game(repo, current_store) as game:
        assert game.read(a, arrived)["scene_id"] == "decision"
        train = game.read(b, arrived)
        assert "站台检修记录" not in str(train) and "a_station_log" not in str(train)
        assert "站台检修记录" in str(game.read(a, arrived))
        assert repo.get_save(arrived["id"]) == old
        duplicate = ok(game.post(b, aligned, envelope))["receipt"]
        assert duplicate["accepted_version"] == old.version and duplicate["duplicate"]
        voted = game.accept(a, arrived, "vote_ending", {"choice": "return_station"})
        final = game.accept(b, voted, "vote_ending", {"choice": "return_station"})
        saved = repo.get_save(final["id"])
        assert final["completed"] and saved.state.puzzles.s05.dispatched is None
        assert (
            sum(
                item.kind == "train_dispatched"
                for item in saved.public_history.milestones
            )
            == 1
        )
