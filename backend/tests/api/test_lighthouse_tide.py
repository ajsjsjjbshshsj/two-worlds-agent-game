"""Exercise Lighthouse 1.2.0 with real storage, routes and socket projections."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from functools import partial
from threading import Barrier, Event
from unittest.mock import patch

import httpx
import pytest

from tests.api.test_command_restart import open_socket, snapshot
from tests.api.test_lighthouse_signal import stage_l02
from tests.api.test_puzzle_foundation import open_game
from tests.contracts.support import Platform, command, error, ok
from tests.domain.test_lighthouse_tide import CLOCK_STEPS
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


def tide(view):
    return view["personal"]["lighthouse_tide"]


def refs(view):
    evidence = tide(view)
    return {"range_id": evidence["range_id"], "scan_id": evidence["scan_id"]}


def stage_signal(game, a, b, pair):
    save = stage_l02(game, {"a": a, "b": b}, game.save(a, pair, version="1.2.0"))
    save = game.accept(b, save, "send_echo_request", {"replace_challenge_id": None})
    echo = save["personal"]["lighthouse_signal"]
    challenge = {"challenge_id": echo["challenge_id"]}
    save = game.accept(
        a, save, "return_echo_reply", challenge | {"beats": echo["beats"][::-1]}
    )
    save = game.accept(b, save, "verify_echo_reply", challenge)
    return game.accept(b, save, "lock_signal", challenge)


def stage_clock(game, a, b, save):
    for role, kind, args in CLOCK_STEPS:
        save = game.accept(a if role == "a" else b, save, kind, args)
    return save


def stage_scan(game, a, b, save):
    save = game.accept(a, save, "inspect_tide_record", {"record_key": "tide_register"})
    save = game.accept(
        a, save, "submit_tide_range", {"reading_id": tide(save)["reading_id"]}
    )
    return game.accept(b, save, "scan_tide_sweep", {"mode": "coastal"})


def check_views(a, b, phase):
    keeper, observer = tide(a), tide(b)
    assert keeper["phase"] == observer["phase"] == phase
    assert keeper["range_id"] == observer["range_id"]
    assert all(key not in observer for key in ("reading", "records", "submitted"))
    assert observer["reading_id"] is None
    assert all(
        item["kind"] != "tide_reading" for item in b["personal"]["puzzle_evidence"]
    )
    assert (
        "scan" not in keeper and keeper["scan_id"] is keeper["verification_id"] is None
    )
    assert "负载仪表" not in keeper["status"] and "擦痕" not in observer["status"]
    assert not any(
        item["kind"] in {"tide_scan", "tide_rescan", "tide_verification"}
        for item in (
            a["personal"]["puzzle_evidence"] + a["personal"]["puzzle_evidence_history"]
        )
    )
    assert a["public"] == b["public"]
    for term in (
        "reading_id",
        "verification_id",
        "tide_register",
        "早段、中段",
        "沿岸",
    ):
        assert term not in str(a["public"])


@pytest.mark.parametrize("backend", ["sqlite", "mongo"])
def test_real_service_restarts_persist_tide_and_lost_confirmation(
    tmp_path, request, backend
):
    if backend == "mongo":
        db, uri = request.getfixturevalue("mongo_database")
        mongo = (uri, db.name)
        repository = partial(MongoRepository, *mongo)
    else:
        mongo = None
        repository = partial(SQLiteRepository, tmp_path / "recovery.sqlite")
    env, address = config(tmp_path, backend, mongo, tide_content=True)
    with httpx.Client(base_url=address, trust_env=False, timeout=15) as http:
        game = Platform(http, lambda: None)
        with server(tmp_path, env, address):
            a = register(http, tmp_path, unique_email(), "守灯人")
            b = register(http, tmp_path, unique_email(), "观测者")
            _, _, pair = game.pair(a=a, b=b)
            save = stage_signal(game, a, b, pair)
            save = stage_clock(game, a, b, save)
            check_views(game.read(a, save), game.read(b, save), "collecting")

        with server(tmp_path, env, address):
            save = stage_scan(game, a, b, game.read(a, save))
            a_view = game.read(a, save)
            source = tide(a_view)["reading"]
            submitted = tide(a_view)["submitted"]
            save = game.accept(
                a, save, "inspect_tide_record", {"record_key": "early_note"}
            )
            assert tide(save)["reading"] != source
            assert tide(save)["submitted"] == submitted
            assert tide(save)["range_id"] == tide(a_view)["range_id"]

        with server(tmp_path, env, address):
            a_view, b_view = game.read(a, save), game.read(b, save)
            check_views(a_view, b_view, "ready_for_rescan")
            assert tide(a_view)["submitted"] == submitted
            with (
                open_socket(address, a, save) as a_socket,
                open_socket(address, b, save) as b_socket,
            ):
                assert snapshot(a_socket) == a_view and snapshot(b_socket) == b_view
                assert source not in str(b_view) and tide(b_view)["scan"] not in str(
                    a_view
                )
                invalid = (
                    ({"verification_id": tide(b_view)["scan_id"]}, "EVIDENCE_STALE"),
                    ({"verification_id": True}, "INVALID_ARGUMENTS"),
                    (
                        {
                            "verification_id": tide(b_view)["scan_id"],
                            "tide_config_rev": 1,
                        },
                        "INVALID_ARGUMENTS",
                    ),
                )
                for params, code in invalid:
                    response = game.post(
                        b, b_view, command(b_view, "confirm_route", params)
                    )
                    assert (
                        source not in response.text
                        and tide(b_view)["scan"] not in response.text
                    )
                    error(response, 422, code)
                with closing(repository()) as repo:
                    old = repo.get_save(save["id"])
                    wrong = command(
                        b_view,
                        "verify_tide_sweep",
                        refs(b_view) | {"scan_id": tide(b_view)["range_id"]},
                    )
                    error(game.post(b, b_view, wrong), 422, "EVIDENCE_STALE")
                    assert repo.get_save(save["id"]) == old
                    assert game.receipt(b, save, wrong["request_id"]) == {
                        "accepted": False
                    }
                save = game.accept(b, b_view, "verify_tide_sweep", refs(b_view))
                a_view, b_view = game.read(a, save), game.read(b, save)
                check_views(a_view, b_view, "verified")
                assert snapshot(a_socket) == a_view and snapshot(b_socket) == b_view

        with server(tmp_path, env, address) as process:
            before = game.read(b, save)
            assert before == b_view
            payload = command(
                before,
                "confirm_route",
                {"verification_id": tide(before)["verification_id"]},
            )
            arm = tmp_path / "hold-response"
            arm.touch()
            with ThreadPoolExecutor(max_workers=1) as pool:
                lost = pool.submit(game.post, b, before, payload)
                until((tmp_path / "committed").exists)
                assert not lost.done()
                process.kill()
                assert process.wait(timeout=5) != 0
                with pytest.raises(httpx.RemoteProtocolError):
                    lost.result(timeout=5)
            arm.unlink()

        with server(tmp_path, env, address):
            a_view, b_view = game.read(a, save), game.read(b, save)
            check_views(a_view, b_view, "confirmed")
            assert b_view["scene_id"] == "decision"
            assert game.receipt(a, save, payload["request_id"]) == {"accepted": False}
            assert game.receipt(b, save, payload["request_id"]) == {
                "accepted": True,
                "request_id": payload["request_id"],
                "accepted_version": b_view["version"],
            }
            repeated = ok(game.post(b, save, payload))
            assert repeated["receipt"]["duplicate"] and repeated["audio_events"] == []
            assert repeated["save"] == b_view
            with (
                open_socket(address, a, save) as a_socket,
                open_socket(address, b, save) as b_socket,
            ):
                assert snapshot(a_socket) == a_view and snapshot(b_socket) == b_view
            with closing(repository()) as repo:
                stored = repo.get_save(save["id"])
                chapter = stored.state.puzzles.l05
                assert (
                    chapter.confirmed.accepted_version
                    == stored.receipts[-1].accepted_version
                    == b_view["version"]
                )
                assert chapter.confirmed.rescan.id != chapter.confirmed.scan.id
                assert chapter.confirmed.submitted_reading.record_key == "tide_register"
                assert not chapter.active_evidence()
                assert [m.kind for m in stored.public_history.milestones].count(
                    "route_confirmed"
                ) == 1


@pytest.fixture(params=["sqlite", "mongo"])
def tide_repository(request):
    return request.getfixturevalue(f"{request.param}_repository_factory")


@pytest.mark.parametrize(
    ("race", "winner"),
    [
        ("power", 0),
        ("power", 1),
        ("range", 0),
        ("range", 1),
        ("scan", 0),
        ("scan", 1),
        ("same-id", 0),
        ("different-id", 1),
    ],
)
def test_real_cas_preserves_l05_atomicity(
    tide_repository, published_story, race, winner
):
    store, publish = published_story
    publish(version="1.2.0", source_version="1.2.0")
    with open_game(tide_repository(), store) as game:
        a, b, pair = game.pair()
        second_session = game.login(b)
        save = stage_scan(
            game, a, b, stage_clock(game, a, b, stage_signal(game, a, b, pair))
        )
        old_refs = refs(save)
        if race == "range":
            keeper = game.accept(
                a, save, "inspect_tide_record", {"record_key": "early_note"}
            )
            save = game.read(b, keeper)
            first = (b, command(save, "verify_tide_sweep", old_refs))
            second = (
                a,
                command(
                    save,
                    "submit_tide_range",
                    {"reading_id": tide(keeper)["reading_id"]},
                ),
            )
        else:
            save = game.accept(b, save, "verify_tide_sweep", old_refs)
            verify = {"verification_id": tide(save)["verification_id"]}
            first = (b, command(save, "confirm_route", verify))
            kind, args = {
                "power": ("route_power", {"target": "shore"}),
                "scan": ("scan_tide_sweep", {"mode": "outer"}),
            }.get(race, ("confirm_route", verify))
            second = (
                second_session,
                first[1] if race == "same-id" else command(save, kind, args),
            )

    barrier = Barrier(2)
    committed = Event()
    candidates = {}

    class OrderedCAS:
        def __init__(self, index):
            self.repository = tide_repository()
            self.index = index

        def __getattr__(self, attr):
            return getattr(self.repository, attr)

        def compare_and_swap_save(self, save_id, expected, candidate):
            candidates[self.index] = expected
            barrier.wait(timeout=10)
            if self.index != winner:
                assert committed.wait(timeout=10)
            try:
                return self.repository.compare_and_swap_save(
                    save_id, expected, candidate
                )
            finally:
                if self.index == winner:
                    committed.set()

    with (
        open_game(OrderedCAS(0), store) as left,
        open_game(OrderedCAS(1), store) as right,
    ):
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending = [
                pool.submit(client.post, actor, save, payload)
                for client, (actor, payload) in zip(
                    (left, right), (first, second), strict=True
                )
            ]
            responses = [task.result(timeout=15) for task in pending]
        assert candidates == {0: save["version"], 1: save["version"]}
        accepted = ok(responses[winner])
        assert not accepted["receipt"]["duplicate"]
        actor, payload = (first, second)[1 - winner]
        if race == "same-id":
            result = ok(responses[1 - winner])
            assert result["receipt"] == accepted["receipt"] | {"duplicate": True}
            assert result["audio_events"] == []
        else:
            error(responses[1 - winner], 409, "VERSION_CONFLICT")
            assert left.receipt(actor, save, payload["request_id"]) == {
                "accepted": False
            }
        current = left.read(b, save)
        assert (
            current["version"]
            == accepted["receipt"]["accepted_version"]
            == save["version"] + 1
        )
        confirmed = race in {"same-id", "different-id"} or (
            race in {"power", "scan"} and winner == 0
        )
        with closing(tide_repository()) as repo:
            stored = repo.get_save(save["id"])
            chapter = stored.state.puzzles.l05
            assert (
                sum(r.accepted_version == stored.version for r in stored.receipts) == 1
            )
            assert [m.kind for m in stored.public_history.milestones].count(
                "route_confirmed"
            ) == int(confirmed)
            assert bool(chapter.confirmed) == confirmed
            if race == "range":
                assert bool(chapter.verification) == (winner == 0)
                assert str(chapter.scan.id) == old_refs["scan_id"]
                assert (str(chapter.tide_range.id) == old_refs["range_id"]) == (
                    winner == 0
                )
            elif not confirmed:
                assert chapter.verification is chapter.rescan is None
                assert (chapter.scan is None) == (race == "power")
                error(
                    left.post(b, current, command(current, "confirm_route", verify)),
                    422,
                    "EVIDENCE_STALE",
                )


def test_actual_npc_input_excludes_both_roles_tide_evidence(request, published_story):
    store, publish = published_story
    publish(version="1.2.0", source_version="1.2.0")
    with open_game(
        request.getfixturevalue("sqlite_repository_factory")(), store
    ) as game:
        a, b, pair = game.pair()
        save = stage_scan(
            game, a, b, stage_clock(game, a, b, stage_signal(game, a, b, pair))
        )
        private = (tide(game.read(a, save))["reading"], tide(save)["scan"])
        with patch.object(
            saves, "build_narrative_context", wraps=saves.build_narrative_context
        ) as context:
            for actor in (a, b):
                response = game.post(
                    actor,
                    save,
                    command(save, "talk", {"question": "接下来应留意什么？"}),
                )
                save = ok(response)["save"]
        assert context.call_count == 2
        for call in context.call_args_list:
            arguments = str(call.kwargs)
            assert all(text not in arguments for text in private)
            assert all(
                key not in arguments for key in ("range_id", "scan_id", "tide_register")
            )


def test_current_tide_references_cannot_cross_saves_or_roles(
    tide_repository, published_story
):
    store, publish = published_story
    publish(version="1.2.0", source_version="1.2.0")
    with open_game(tide_repository(), store) as game:
        a, b, pair = game.pair()
        left = stage_scan(
            game, a, b, stage_clock(game, a, b, stage_signal(game, a, b, pair))
        )
        left = game.accept(b, left, "verify_tide_sweep", refs(left))
        c, d, other_pair = game.pair()
        right = stage_scan(
            game, c, d, stage_clock(game, c, d, stage_signal(game, c, d, other_pair))
        )
        right = game.accept(d, right, "verify_tide_sweep", refs(right))
        left_proof = tide(left)["verification_id"]
        right_proof = tide(right)["verification_id"]
        assert left_proof != right_proof
        for actor, args, status, code in (
            (c, {"verification_id": right_proof}, 422, "ROLE_FORBIDDEN"),
            (d, {"verification_id": left_proof}, 422, "EVIDENCE_STALE"),
        ):
            payload = command(right, "confirm_route", args)
            response = game.post(actor, right, payload)
            error(response, status, code)
            assert left_proof not in response.text and right_proof not in response.text
            assert game.receipt(actor, right, payload["request_id"]) == {
                "accepted": False
            }
        assert game.read(d, right) == right
        assert game.read(b, left) == left
