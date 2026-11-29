"""Drive the authored L03 through real FastAPI, SQLite/MongoDB and TCP sockets."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from functools import partial
from threading import Barrier, Event
from uuid import NAMESPACE_URL, uuid5

import httpx
import pytest

from tests.api.test_command_restart import open_socket, snapshot
from tests.api.test_puzzle_foundation import open_game
from tests.contracts.support import Platform, command, error, ok
from tests.domain.test_lighthouse_signal import SETUP
from tests.identity_support import unique_email
from tests.restart_support import config, register, server, until
from tests.storage.conftest import mongo_database, sqlite_repository_factory  # noqa: F401
from twoworlds.storage.mongo import MongoRepository
from twoworlds.storage.sqlite import SQLiteRepository


@pytest.fixture(params=["sqlite", "mongo"])
def l03_repository(request):
    return request.getfixturevalue(f"{request.param}_repository_factory")


def stage_l02(game, actors, save):
    for role, kind, args in SETUP:
        save = game.accept(actors[role], save, kind, args)
    return save


def current_signal(save):
    return save["personal"]["lighthouse_signal"]


def check_role_views(a, b, phase):
    a_signal = current_signal(a)
    b_signal = current_signal(b)
    assert a["role"] == "a" and b["role"] == "b"
    assert a_signal["phase"] == b_signal["phase"] == phase
    assert a_signal["challenge_id"] == b_signal["challenge_id"]
    assert a_signal["beats"] == b_signal["beats"]
    assert "own_reply" not in b_signal and "private_hint" not in b_signal
    assert "private_hint" in a_signal and a_signal["contrast_confirmed"]
    assert a["public"] == b["public"]
    assert "challenge_id" not in str(a["public"]) and "逆序" not in str(a["public"])
    assert not any(item["kind"] == "lock_signal" for item in b["available_actions"])
    assert all(item["kind"] != "reply" for item in b["personal"]["puzzle_evidence"])
    assert all(
        item["kind"] != "challenge" for item in a["personal"]["puzzle_evidence_history"]
    )
    locked = [
        item
        for item in a["public"]["recap"]["milestones"]
        if item["kind"] == "signal_locked"
    ]
    assert len(locked) == (1 if phase == "locked" else 0)


@pytest.mark.parametrize("backend", ["sqlite", "mongo"])
def test_l03_process_restarts_live_projection_and_lost_lock_response(
    tmp_path, request, backend
):
    if backend == "mongo":
        db, uri = request.getfixturevalue("mongo_database")
        mongo = (uri, db.name)
        new_repo = partial(MongoRepository, *mongo)
    else:
        mongo = None
        new_repo = partial(SQLiteRepository, tmp_path / "recovery.sqlite")
    env, address = config(tmp_path, backend, mongo, signal_content=True)
    with httpx.Client(base_url=address, trust_env=False, timeout=15) as http:
        game = Platform(http, lambda: None)
        with server(tmp_path, env, address):
            a = register(http, tmp_path, unique_email(), "守灯人")
            b = register(http, tmp_path, unique_email(), "观测者")
            actors = {"a": a, "b": b}
            _, _, pair = game.pair(a=a, b=b)
            save = stage_l02(game, actors, game.save(a, pair, version="1.1.0"))
            assert save["version"] == 7

        steps = (
            ("idle", "b", "send_echo_request"),
            ("open", "a", "return_echo_reply"),
            ("responded", "b", "verify_echo_reply"),
            ("verified", "b", "lock_signal"),
        )
        for phase, role, kind in steps:
            with server(tmp_path, env, address) as process:
                a_view, b_view = game.read(a, save), game.read(b, save)
                check_role_views(a_view, b_view, phase)
                signal = current_signal(a_view)
                with (
                    open_socket(address, a, save) as a_socket,
                    open_socket(address, b, save) as b_socket,
                ):
                    assert snapshot(a_socket) == a_view and snapshot(b_socket) == b_view
                    identifier = signal["challenge_id"]
                    if kind == "send_echo_request":
                        args = {"replace_challenge_id": None}
                    elif kind == "return_echo_reply":
                        wrong = command(
                            a_view,
                            kind,
                            {"challenge_id": identifier, "beats": signal["beats"]},
                        )
                        with closing(new_repo()) as db:
                            prior = db.get_save(save["id"])
                            error(game.post(a, a_view, wrong), 422, "ECHO_REPLY_WRONG")
                            assert game.receipt(a, save, wrong["request_id"]) == {
                                "accepted": False
                            }
                            assert db.get_save(save["id"]) == prior
                        for invalid in (
                            {"challenge_id": identifier, "beats": "short,long"},
                            {"challenge_id": identifier, "beats": [True, "short"]},
                            {
                                "challenge_id": identifier,
                                "beats": signal["beats"],
                                "optics_rev": 3,
                            },
                        ):
                            error(
                                game.post(a, a_view, command(a_view, kind, invalid)),
                                422,
                                "INVALID_ARGUMENTS",
                            )
                        forged = {
                            "challenge_id": str(uuid5(NAMESPACE_URL, "not-current")),
                            "beats": signal["beats"],
                        }
                        error(
                            game.post(a, a_view, command(a_view, kind, forged)),
                            422,
                            "EVIDENCE_STALE",
                        )
                        args = {
                            "challenge_id": identifier,
                            "beats": signal["beats"][::-1],
                        }
                    else:
                        args = {"challenge_id": identifier}

                    payload = command(a_view, kind, args)
                    if kind != "lock_signal":
                        result = ok(game.post(actors[role], a_view, payload))
                        assert snapshot(a_socket) == game.read(a, save)
                        assert snapshot(b_socket) == game.read(b, save)
                        duplicate = ok(game.post(actors[role], a_view, payload))
                        assert duplicate["receipt"] == result["receipt"] | {
                            "duplicate": True
                        }
                        save = result["save"]
                        continue

                    arm = tmp_path / "hold-response"
                    arm.touch()
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        lost = pool.submit(game.post, b, a_view, payload)
                        until((tmp_path / "committed").exists)
                        assert not lost.done()
                        process.kill()
                        assert process.wait(timeout=5) != 0
                        with pytest.raises(httpx.RemoteProtocolError):
                            lost.result(timeout=5)
                    arm.unlink()

        with server(tmp_path, env, address):
            a_view, b_view = game.read(a, save), game.read(b, save)
            check_role_views(a_view, b_view, "locked")
            assert a_view["scene_id"] == b_view["scene_id"] == "repair"
            assert a_view["version"] == b_view["version"] == 11
            assert game.receipt(b, save, payload["request_id"]) == {
                "accepted": True,
                "request_id": payload["request_id"],
                "accepted_version": 11,
            }
            assert game.receipt(a, save, payload["request_id"]) == {"accepted": False}
            repeated = ok(game.post(b, save, payload))
            assert (
                repeated["receipt"]["duplicate"] is True
                and repeated["audio_events"] == []
            )
            assert repeated["save"] == b_view
            with (
                open_socket(address, a, save) as a_socket,
                open_socket(address, b, save) as b_socket,
            ):
                assert snapshot(a_socket) == a_view and snapshot(b_socket) == b_view
            with closing(new_repo()) as db:
                stored = db.get_save(save["id"])
                assert (
                    stored.state.puzzles.l03.locked.accepted_version
                    == stored.receipts[-1].accepted_version
                    == 11
                )
                assert not stored.state.puzzles.l03.active_evidence()
                assert [item.kind for item in stored.public_history.milestones].count(
                    "signal_locked"
                ) == 1
            error(
                game.post(b, b_view, command(b_view, "lock_signal", args)),
                422,
                "PUZZLE_COMPLETE",
            )


@pytest.mark.parametrize("conflict", ["reply-replacement", "lock-optics"])
@pytest.mark.parametrize("winner", [0, 1])
def test_l03_cas_conflicts_leave_no_partial_progress(
    l03_repository, published_story, conflict, winner
):
    store, publish = published_story
    publish(version="1.1.0", source_version="1.1.0")
    with open_game(l03_repository(), store) as game:
        a, b, pair = game.pair()
        save = stage_l02(game, {"a": a, "b": b}, game.save(a, pair, version="1.1.0"))
        save = game.accept(b, save, "send_echo_request", {"replace_challenge_id": None})
        signal = current_signal(save)
        target = signal["challenge_id"]
        reply = {"challenge_id": target, "beats": signal["beats"][::-1]}
        if conflict == "lock-optics":
            save = game.accept(a, save, "return_echo_reply", reply)
            save = game.accept(b, save, "verify_echo_reply", {"challenge_id": target})
            first = (b, command(save, "lock_signal", {"challenge_id": target}))
            second = (
                a,
                command(save, "set_emitter", {"angle": 180, "pattern": "steady"}),
            )
        else:
            first = (a, command(save, "return_echo_reply", reply))
            second = (
                b,
                command(save, "send_echo_request", {"replace_challenge_id": target}),
            )

    barrier = Barrier(2)
    winner_committed = Event()

    class OrderedCAS:
        def __init__(self, index):
            self.repo = l03_repository()
            self.index = index

        def __getattr__(self, name):
            return getattr(self.repo, name)

        def compare_and_swap_save(self, save_id, expected, candidate):
            barrier.wait(timeout=10)
            if self.index != winner:
                assert winner_committed.wait(timeout=10)
            try:
                return self.repo.compare_and_swap_save(save_id, expected, candidate)
            finally:
                if self.index == winner:
                    winner_committed.set()

    with (
        open_game(OrderedCAS(0), store) as left,
        open_game(OrderedCAS(1), store) as right,
    ):
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(client.post, actor, save, payload)
                for client, (actor, payload) in zip(
                    (left, right), (first, second), strict=True
                )
            ]
            responses = [future.result(timeout=15) for future in futures]
        accepted = ok(responses[winner])
        error(responses[1 - winner], 409, "VERSION_CONFLICT")
        loser_actor, loser_command = (first, second)[1 - winner]
        assert left.receipt(loser_actor, save, loser_command["request_id"]) == {
            "accepted": False
        }
        current = left.read(a, save)
        assert (
            current["version"]
            == accepted["receipt"]["accepted_version"]
            == save["version"] + 1
        )
        if conflict == "lock-optics":
            assert current_signal(current)["phase"] == (
                "locked" if winner == 0 else "invalidated"
            )
            if winner == 1:
                error(
                    left.post(
                        b,
                        current,
                        command(current, "lock_signal", {"challenge_id": target}),
                    ),
                    422,
                    "EVIDENCE_STALE",
                )
        elif winner == 0:
            assert current_signal(current)["phase"] == "responded"
        else:
            assert current_signal(current)["phase"] == "open"
            assert current_signal(current)["challenge_id"] != target
            error(
                left.post(a, current, command(current, "return_echo_reply", reply)),
                422,
                "EVIDENCE_STALE",
            )
