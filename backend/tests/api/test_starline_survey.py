"""Real Save CAS, two-role TCP projections and process restart for Starline S03."""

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


def survey(view):
    return view["personal"]["starline_survey"]


def ready(game, a, b, pair):
    save = game.save(a, pair, script="starline", version="1.2.0")
    for role, kind, args in (
        *TRACE[:4],
        ("a", "set_echo_baffle", {"position": "damped"}),
        ("b", "capture_echo_profile", {}),
    ):
        save = game.accept(a if role == "a" else b, save, kind, args)
    return save


def references(view):
    current = survey(view)
    return {
        "survey_batch_id": current["batch_id"],
        "reference_id": current["reference_id"],
        "near_sample_id": current["near"]["id"],
        "far_sample_id": current["far"]["id"],
    }


def measure_near(game, b, save):
    save = game.accept(b, save, "start_track_survey", {"replace_batch_id": None})
    return game.accept(
        b,
        save,
        "take_track_sample",
        {
            "survey_batch_id": survey(save)["batch_id"],
            "sample_type": "near",
            "aim": "near_anchor",
        },
    )


def mark(game, a, save, marker_key):
    return game.accept(a, save, "mark_track_reference", {"marker_key": marker_key})


def far_args(view):
    return {
        "survey_batch_id": survey(view)["batch_id"],
        "sample_type": "far",
        "aim": "bridge_anchor",
    }


def phase_views(a, b, phase):
    public = a["public"]
    assert public == b["public"]
    station, train = survey(a), survey(b)
    assert station["phase"] == train["phase"] == phase
    for key in (
        "batch_id",
        "reference_id",
        "near",
        "far",
        "verification_id",
        "near_options",
        "far_options",
    ):
        assert key not in station
    for key in ("maintenance_map", "markers", "selected_marker"):
        assert key not in train
    assert "main_pin" not in str(b) and station["maintenance_map"] not in str(b)
    assert "near_anchor" not in str(a) and "bridge_anchor" not in str(a)
    assert "near_sample" not in str(a["personal"]["puzzle_evidence"])
    assert "far_sample" not in str(a["personal"]["puzzle_evidence"])
    assert "track_reference" not in str(b["personal"]["puzzle_evidence"])
    assert all(
        key not in str(public)
        for key in ("main_pin", "reference_id", "near", "far", "anchor")
    )
    published = phase in {"published", "installed"}
    assert station["segment"] == train["segment"] == ("bridge_2" if published else None)
    assert sum(
        m["kind"] == "track_scanned" for m in public["recap"]["milestones"]
    ) == int(published)
    return public


@pytest.mark.parametrize("backend", ["sqlite", "mongo"])
def test_survey_publication_survives_lost_response_process_restart_and_socket_reconnect(
    tmp_path, request, backend
):
    if backend == "mongo":
        db, uri = request.getfixturevalue("mongo_database")
        mongo = (uri, db.name)
        repository = partial(MongoRepository, *mongo)
    else:
        mongo = None
        repository = partial(SQLiteRepository, tmp_path / "recovery.sqlite")
    env, address = config(tmp_path, backend, mongo, starline_survey_content=True)
    with httpx.Client(base_url=address, trust_env=False, timeout=15) as http:
        game = Platform(http, lambda: None)
        with server(tmp_path, env, address):
            a = register(http, tmp_path, unique_email(), "站台")
            b = register(http, tmp_path, unique_email(), "司机")
            _, _, pair = game.pair(a=a, b=b)
            save = ready(game, a, b, pair)
            with (
                open_socket(address, a, save) as ws_a,
                open_socket(address, b, save) as ws_b,
            ):
                assert snapshot(ws_a) == game.read(a, save)
                assert snapshot(ws_b) == game.read(b, save)
            save = measure_near(game, b, save)
            before = survey(save)
            save = mark(game, a, save, "main_pin")
            b_view = game.read(b, save)
            assert survey(b_view)["near"] == before["near"]
            with (
                open_socket(address, a, save) as ws_a,
                open_socket(address, b, save) as ws_b,
            ):
                assert snapshot(ws_a) == save and snapshot(ws_b) == b_view
                far = game.accept(b, save, "take_track_sample", far_args(b_view))
                a_snapshot, b_snapshot = snapshot(ws_a), snapshot(ws_b)
                assert (a_snapshot, b_snapshot) == (game.read(a, far), far)
                phase_views(a_snapshot, b_snapshot, "ready_to_verify")
                args = references(far)
                forged = command(
                    far,
                    "verify_track_samples",
                    args | {"far_sample_id": args["near_sample_id"]},
                )
                response = game.post(b, far, forged)
                error(response, 422, "EVIDENCE_STALE")
                assert all(
                    identifier not in response.text for identifier in args.values()
                )
                assert game.receipt(b, far, forged["request_id"]) == {"accepted": False}
                assert game.read(b, far) == far
                save = game.accept(b, far, "verify_track_samples", args)
                a_snapshot, b_snapshot = snapshot(ws_a), snapshot(ws_b)
                assert (a_snapshot, b_snapshot) == (game.read(a, save), save)
                phase_views(a_snapshot, b_snapshot, "verified")

        with server(tmp_path, env, address) as process:
            before = game.read(b, save)
            assert before == b_snapshot
            payload = command(
                before,
                "scan_track",
                {"verification_id": survey(before)["verification_id"]},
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
            phase_views(a_view, b_view, "published")
            assert b_view["version"] == a_view["version"] == 12
            assert game.receipt(b, save, payload["request_id"]) == {
                "accepted": True,
                "request_id": payload["request_id"],
                "accepted_version": 12,
            }
            assert game.receipt(a, save, payload["request_id"]) == {"accepted": False}
            duplicate = ok(game.post(b, save, payload))
            assert duplicate["receipt"]["duplicate"] and duplicate["audio_events"] == []
            assert duplicate["save"] == b_view
            error(
                game.post(
                    b,
                    save,
                    payload | {"args": {"verification_id": args["near_sample_id"]}},
                ),
                409,
                "REQUEST_ID_REUSED",
            )
            with (
                open_socket(address, a, save) as ws_a,
                open_socket(address, b, save) as ws_b,
            ):
                assert snapshot(ws_a) == a_view and snapshot(ws_b) == b_view
                installed = game.accept(
                    a, a_view, "install_rail", {"segment": "bridge_2"}
                )
                assert snapshot(ws_a) == installed
                installed_b = snapshot(ws_b)
                phase_views(installed, installed_b, "installed")
                assert installed["scene_id"] == installed_b["scene_id"] == "boarding"
            with closing(repository()) as repo:
                stored = repo.get_save(save["id"])
                assert stored.state.puzzles.s02.verified.accepted_version == 6
                chapter = stored.state.puzzles.s03
                assert (
                    chapter.published.accepted_version
                    == stored.receipts[-2].accepted_version
                    == 12
                )
                assert (
                    len(chapter.published.evidence()) == 5
                    and not chapter.active_evidence()
                )
                assert (
                    chapter.installed.accepted_version
                    == stored.receipts[-1].accepted_version
                    == 13
                )


@pytest.fixture(params=["sqlite", "mongo"])
def survey_repository(request):
    return request.getfixturevalue(f"{request.param}_repository_factory")


@pytest.mark.parametrize("race", ["reference-far", "config-publish"])
@pytest.mark.parametrize("winner", [0, 1])
def test_survey_cas_guards_against_real_concurrent_changes(
    survey_repository, published_story, monkeypatch, race, winner
):
    store, publish = published_story
    publish(identifier="starline", version="1.2.0", source_version="1.2.0")
    with open_game(survey_repository(), store) as game:
        a, b, pair = game.pair()
        before = measure_near(game, b, ready(game, a, b, pair))
        before = game.read(b, mark(game, a, before, "main_pin"))
        if race == "reference-far":
            left = ("mark_track_reference", {"marker_key": "crossbeam_pin"})
            right = ("take_track_sample", far_args(before))
        else:
            far = game.accept(b, before, "take_track_sample", far_args(before))
            before = game.accept(b, far, "verify_track_samples", references(far))
            left = ("set_echo_gate", {"position": "west"})
            right = (
                "scan_track",
                {"verification_id": survey(before)["verification_id"]},
            )

    repositories = [survey_repository(), survey_repository()]
    barrier = Barrier(2)
    committed = Event()
    starts = {}
    for index, repository in enumerate(repositories):

        def compare(
            save_id,
            expected,
            candidate,
            *,
            index=index,
            write=repository.compare_and_swap_save,
        ):
            starts[index] = expected
            barrier.wait(timeout=10)
            if index != winner:
                assert committed.wait(timeout=10)
            try:
                return write(save_id, expected, candidate)
            finally:
                if index == winner:
                    committed.set()

        monkeypatch.setattr(repository, "compare_and_swap_save", compare)

    actions = ((a, command(before, *left)), (b, command(before, *right)))
    with (
        open_game(repositories[0], store) as station,
        open_game(repositories[1], store) as train,
    ):
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [
                pool.submit(client.post, actor, before, payload)
                for client, (actor, payload) in zip(
                    (station, train), actions, strict=True
                )
            ]
            responses = [job.result(timeout=15) for job in jobs]
        assert starts == {0: before["version"], 1: before["version"]}
        assert (
            ok(responses[winner])["receipt"]["accepted_version"]
            == before["version"] + 1
        )
        error(responses[1 - winner], 409, "VERSION_CONFLICT")
        actor, payload = actions[1 - winner]
        assert station.receipt(actor, before, payload["request_id"]) == {
            "accepted": False
        }
        with closing(survey_repository()) as repo:
            stored = repo.get_save(before["id"])
            chapter = stored.state.puzzles.s03
            assert len(stored.receipts) == stored.version == before["version"] + 1
            assert stored.state.fact("echo_profile_verified")
            assert chapter.verification is None
            if race == "reference-far":
                if winner == 0:
                    assert (
                        chapter.reference.marker_key == "crossbeam_pin"
                        and chapter.batch is chapter.far is None
                    )
                else:
                    assert (
                        chapter.reference.marker_key == "main_pin"
                        and chapter.far.reference_id == chapter.reference.id
                    )
                assert not chapter.published
            elif winner == 0:
                assert not chapter.active_evidence() and not chapter.published
                assert stored.state.device("echo_gate", "position") == "west"
            else:
                assert (
                    chapter.published.segment == "bridge_2"
                    and not chapter.active_evidence()
                )
                assert stored.state.device("echo_gate", "position") == "east"


def test_api_accepts_explicit_null_for_reference_revocation_and_npc_keeps_inputs_private(
    request, published_story
):
    store, publish = published_story
    publish(identifier="starline", version="1.2.0", source_version="1.2.0")
    with open_game(
        request.getfixturevalue("sqlite_repository_factory")(), store
    ) as game:
        a, b, pair = game.pair()
        save = mark(game, a, ready(game, a, b, pair), "main_pin")
        save = measure_near(game, b, save)
        before = survey(save)
        with patch.object(
            saves, "build_narrative_context", wraps=saves.build_narrative_context
        ) as build:
            a_view = game.accept(a, save, "talk", {"question": "现在能做什么？"})
            save = game.accept(b, a_view, "talk", {"question": "现在能做什么？"})
        station, train = (call.kwargs for call in build.call_args_list)
        assert all(
            term not in str(station)
            for term in ("near_anchor", "bridge_1", "bridge_2", before["near"]["id"])
        )
        assert all(
            term not in str(train)
            for term in ("main_pin", survey(a_view)["maintenance_map"])
        )
        current = mark(game, a, save, None)
        assert (
            survey(current)["selected_marker"] is None
            and not survey(current)["reference_set"]
        )
        assert survey(game.read(b, current))["batch_id"] is None
