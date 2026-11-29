"""Drive authored Starline S02 through real routes, SQLite/MongoDB, and TCP WS."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from functools import partial
from threading import Barrier, Event
from unittest.mock import patch

import httpx
import pytest

from tests.api.test_command_restart import open_socket, snapshot
from tests.api.test_puzzle_foundation import open_game
from tests.contracts.support import Platform, command, error, ok
from tests.domain.test_starline import TRACE
from tests.identity_support import unique_email
from tests.restart_support import config, register, server, until
from tests.storage.conftest import (  # noqa: F401
    mongo_database,
    mongo_repository_factory,
    sqlite_repository_factory,
)
from twoworlds.application import saves
from twoworlds.storage.mongo import MongoRepository
from twoworlds.storage.sqlite import SQLiteRepository


def echo(save):
    return save["personal"]["starline_echo"]


def prepare(game, a, b, pair):
    save = game.save(a, pair, script="starline", version="1.1.0")
    for role, kind, args in TRACE[:4]:
        save = game.accept(a if role == "a" else b, save, kind, args)
    return save


def move(game, a, save, position):
    return game.accept(a, save, "set_echo_baffle", {"position": position})


def check_views(a, b, *, verified):
    station, train = echo(a), echo(b)
    assert station["verified"] is train["verified"] is verified
    assert a["public"] == b["public"]
    assert all(field not in station for field in ("readout", "samples", "shape"))
    assert all(
        field not in train for field in ("position", "options", "maintenance_hint")
    )
    assert "echo_baffle" not in b["personal"]["devices"]
    assert station["maintenance_hint"] not in str(b)
    assert train["readout"] not in str(a)
    assert all(
        "echo_profile" != item["kind"]
        for view in (a, b)
        for item in view["personal"]["puzzle_evidence"]
    )
    assert all(
        action["kind"] not in {"scan_track", "install_rail"}
        for view in (a, b)
        for action in view["available_actions"]
    )
    steps = [
        item
        for item in a["public"]["recap"]["milestones"]
        if item["kind"] == "echo_profile_verified"
    ]
    assert len(steps) == int(verified)


@pytest.mark.parametrize("backend", ["sqlite", "mongo"])
def test_echo_process_restart_and_lost_capture_response(tmp_path, request, backend):
    if backend == "mongo":
        db, uri = request.getfixturevalue("mongo_database")
        mongo = (uri, db.name)
        repository = partial(MongoRepository, *mongo)
    else:
        mongo = None
        repository = partial(SQLiteRepository, tmp_path / "recovery.sqlite")
    env, address = config(tmp_path, backend, mongo, starline_echo_content=True)
    with httpx.Client(base_url=address, trust_env=False, timeout=15) as http:
        game = Platform(http, lambda: None)
        with server(tmp_path, env, address):
            a = register(http, tmp_path, unique_email(), "站台")
            b = register(http, tmp_path, unique_email(), "司机")
            _, _, pair = game.pair(a=a, b=b)
            save = prepare(game, a, b, pair)
            a_view, b_view = game.read(a, save), game.read(b, save)
            check_views(a_view, b_view, verified=False)
            assert echo(b_view)["shape"] == "reflection"
            failed = command(b_view, "capture_echo_profile", {})
            with closing(repository()) as repo:
                before = repo.get_save(save["id"])
                err = game.post(b, b_view, failed)
                error(err, 422, "ECHO_PROFILE_REFLECTION")
                assert echo(a_view)["maintenance_hint"] not in err.text
                assert "stowed" not in err.text
                assert game.receipt(b, b_view, failed["request_id"]) == {
                    "accepted": False
                }
                assert repo.get_save(save["id"]) == before
            with (
                open_socket(address, a, save) as ws_a,
                open_socket(address, b, save) as ws_b,
            ):
                assert snapshot(ws_a) == a_view and snapshot(ws_b) == b_view
                save = move(game, a, save, "damped")
                assert snapshot(ws_a) == save
                live = snapshot(ws_b)
                assert (
                    live == game.read(b, save) and echo(live)["shape"] == "track_peak"
                )
            assert game.read(a, save)["version"] == 5

        with server(tmp_path, env, address) as process:
            assert game.read(b, save) == live
            payload = command(live, "capture_echo_profile", {})
            arm = tmp_path / "hold-response"
            arm.touch()
            with ThreadPoolExecutor(max_workers=1) as pool:
                lost = pool.submit(game.post, b, live, payload)
                until((tmp_path / "committed").exists)
                assert not lost.done()
                process.kill()
                assert process.wait(timeout=5) != 0
                with pytest.raises(httpx.RemoteProtocolError):
                    lost.result(timeout=5)
            arm.unlink()

        with server(tmp_path, env, address):
            a_view, b_view = game.read(a, save), game.read(b, save)
            check_views(a_view, b_view, verified=True)
            assert a_view["version"] == b_view["version"] == 6
            assert game.receipt(a, save, payload["request_id"]) == {"accepted": False}
            assert game.receipt(b, save, payload["request_id"]) == {
                "accepted": True,
                "request_id": payload["request_id"],
                "accepted_version": 6,
            }
            duplicate = ok(game.post(b, save, payload))
            assert duplicate["receipt"]["duplicate"] and duplicate["audio_events"] == []
            assert duplicate["save"] == b_view
            error(
                game.post(b, save, payload | {"args": {"profile_type": "track_peak"}}),
                409,
                "REQUEST_ID_REUSED",
            )
            error(
                game.post(b, b_view, command(b_view, "capture_echo_profile", {})),
                422,
                "ECHO_PROFILE_ALREADY_VERIFIED",
            )
            for actor, kind, args in (
                (b, "scan_track", {}),
                (a, "install_rail", {"segment": "bridge_2"}),
            ):
                error(
                    game.post(actor, b_view, command(b_view, kind, args)),
                    422,
                    "ACTION_UNAVAILABLE",
                )
            with (
                open_socket(address, a, save) as ws_a,
                open_socket(address, b, save) as ws_b,
            ):
                assert snapshot(ws_a) == a_view and snapshot(ws_b) == b_view
                changed = move(game, a, a_view, "crosswise")
                assert snapshot(ws_a) == changed
                changed_b = snapshot(ws_b)
                check_views(changed, changed_b, verified=True)
                assert echo(changed_b)["shape"] == "unreadable"
            with closing(repository()) as repo:
                stored = repo.get_save(save["id"])
                milestone = stored.state.puzzles.s02.verified
                assert (
                    milestone.accepted_version
                    == milestone.sample.accepted_version
                    == stored.receipts[-2].accepted_version
                    == 6
                )
                assert (
                    milestone.sample.baffle == "damped"
                    and echo(changed)["position"] == "crosswise"
                )
                assert len(stored.state.puzzles.s02.consumed_evidence()) == 1
        log = (tmp_path / "console.log").read_text()
        for private in (
            echo(a_view)["maintenance_hint"],
            echo(b_view)["readout"],
            str(milestone.sample.id),
            "crosswise",
        ):
            assert private not in log


@pytest.fixture(params=["sqlite", "mongo"])
def echo_repository(request):
    return request.getfixturevalue(f"{request.param}_repository_factory")


@pytest.mark.parametrize("capture_wins", [False, True])
def test_baffle_change_and_capture_compete_in_real_cas(
    echo_repository, published_story, monkeypatch, capture_wins
):
    store, publish = published_story
    publish(identifier="starline", version="1.1.0", source_version="1.1.0")
    with open_game(echo_repository(), store) as game:
        a, b, pair = game.pair()
        save = move(game, a, prepare(game, a, b, pair), "damped")

    repositories = [echo_repository(), echo_repository()]
    winner = int(capture_wins)
    barrier = Barrier(2)
    committed = Event()
    seen = {}

    for index, repository in enumerate(repositories):

        def compare(
            save_id,
            expected,
            candidate,
            *,
            index=index,
            write=repository.compare_and_swap_save,
        ):
            seen[index] = expected
            barrier.wait(timeout=10)
            if index != winner:
                assert committed.wait(timeout=10)
            try:
                return write(save_id, expected, candidate)
            finally:
                if index == winner:
                    committed.set()

        monkeypatch.setattr(repository, "compare_and_swap_save", compare)

    actions = (
        (a, command(save, "set_echo_baffle", {"position": "stowed"})),
        (b, command(save, "capture_echo_profile", {})),
    )
    with (
        open_game(repositories[0], store) as left,
        open_game(repositories[1], store) as right,
    ):
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [
                pool.submit(client.post, actor, save, payload)
                for client, (actor, payload) in zip((left, right), actions, strict=True)
            ]
            responses = [job.result(timeout=15) for job in jobs]
        assert seen == {0: 5, 1: 5}
        accepted = ok(responses[winner])
        assert accepted["receipt"]["accepted_version"] == 6
        error(responses[1 - winner], 409, "VERSION_CONFLICT")
        loser, payload = actions[1 - winner]
        assert left.receipt(loser, save, payload["request_id"]) == {"accepted": False}
        with closing(echo_repository()) as repo:
            stored = repo.get_save(save["id"])
            assert stored.version == 6 and len(stored.receipts) == 6
            assert bool(stored.state.puzzles.s02.verified) is capture_wins
            assert len(stored.state.puzzles.s02.consumed_evidence()) == int(
                capture_wins
            )
            assert len(stored.public_history.milestones) == int(capture_wins)
            assert stored.state.device("echo_baffle", "position") == (
                "damped" if capture_wins else "stowed"
            )


def test_npc_input_does_not_include_partner_echo_data(request, published_story):
    store, publish = published_story
    publish(identifier="starline", version="1.1.0", source_version="1.1.0")
    with open_game(
        request.getfixturevalue("sqlite_repository_factory")(), store
    ) as game:
        a, b, pair = game.pair()
        save = move(game, a, prepare(game, a, b, pair), "damped")
        save = game.accept(b, save, "capture_echo_profile", {})
        a_view, b_view = game.read(a, save), game.read(b, save)
        with patch.object(
            saves, "build_narrative_context", wraps=saves.build_narrative_context
        ) as build:
            for actor in (a, b):
                save = game.accept(actor, save, "talk", {"question": "发生了什么？"})
        assert build.call_count == 2
        station, train = (call.kwargs for call in build.call_args_list)
        assert echo(b_view)["readout"] not in str(station) and str(
            echo(b_view)["samples"]
        ) not in str(station)
        assert all(
            term not in str(train)
            for term in ("echo_baffle", "damped", echo(a_view)["maintenance_hint"])
        )
        for view in (station, train):
            assert echo(a_view)["maintenance_hint"] not in str(view)
            assert {
                "kind": "echo_profile_verified",
                "subject_id": "echo_profile_verified",
            } in view["public_milestones"]
