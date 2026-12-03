import pytest
from pydantic import ValidationError

from tests.domain.test_starline_echo import reject, run, scope
from tests.domain.test_starline_survey import script as survey_script, verified
from twoworlds.content.schema import (
    STARLINE_APPROACH_ACTIONS,
    STATION_CROSSCHECK_FACT,
    ScriptVersion,
)
from twoworlds.domain.engine import apply_command, validate_state
from twoworlds.domain.mechanics import starline_approach
from twoworlds.domain.models import GameState
from twoworlds.domain.projection import project_save

script = survey_script


def installed(script):
    state = verified(script)
    state = run(
        state,
        script,
        "b",
        "scan_track",
        verification_id=str(state.puzzles.s03.verification.id),
    ).state
    return run(state, script, "a", "install_rail", segment="bridge_2").state


def signaled(script):
    state = run(
        installed(script),
        script,
        "b",
        "allocate_power",
        engine=True,
        sonar=False,
        lamp=True,
    ).state
    return run(state, script, "b", "confirm_signal").state


OPTICS = {"shade": "glass_panel", "marks": "double_mark"}
DRIVE = {"engine": True, "sonar": False, "lamp": True}


def test_signal_needs_the_station_observation_and_train_confirmation(script):
    reject(
        installed(script),
        script,
        "a",
        "verify_station_signal",
        "SIGNAL_NOT_CONFIRMED",
        **OPTICS,
    )
    state = signaled(script)
    reject(
        state, script, "a", "share_clue", "CLUE_NOT_SHAREABLE", clue_id="a_station_log"
    )
    reject(
        state,
        script,
        "a",
        "set_platform",
        "STATION_SIGNAL_NOT_CROSSCHECKED",
        track="track_2",
    )
    reject(state, script, "b", "verify_station_signal", "ROLE_FORBIDDEN", **OPTICS)
    reject(
        state,
        script,
        "a",
        "verify_station_signal",
        "STATION_SIGNAL_MISMATCH",
        **(OPTICS | {"shade": "lamp_hood"}),
    )
    checked = run(state, script, "a", "verify_station_signal", **OPTICS).state
    assert checked.fact("station_signal_crosschecked") is True
    assert checked.scene_id == "boarding"
    reject(checked, script, "a", "verify_station_signal", "NO_STATE_CHANGE", **OPTICS)


def aligned(script):
    state = run(signaled(script), script, "a", "verify_station_signal", **OPTICS).state
    return run(state, script, "a", "set_platform", track="track_2").state


def permitted(script):
    state = run(aligned(script), script, "a", "inspect_platform_clearance").state
    state = run(
        state,
        script,
        "a",
        "lock_platform_alignment",
        clearance_id=str(state.puzzles.s05.clearance.id),
    ).state
    return run(
        state,
        script,
        "b",
        "confirm_approach_check",
        lock_id=str(state.puzzles.s05.lock.id),
    ).state


def test_dispatch_consumes_the_current_permit_in_the_same_world_transition(script):
    state = permitted(script)
    old = state.puzzles.s05
    result = run(state, script, "b", "dispatch_train", permit_id=str(old.permit.id))
    approach = result.state.puzzles.s05
    assert approach.dispatched.evidence() == (old.clearance, old.lock, old.permit)
    assert (
        approach.dispatched.accepted_version
        == result.state.version
        == state.version + 1
    )
    assert not approach.active_evidence()
    assert result.state.fact("train_dispatched") is True
    assert result.state.scene_id == "decision"
    assert sum(event.subject_id == "train_dispatched" for event in result.events) == 1
    reject(
        result.state,
        script,
        "b",
        "dispatch_train",
        "PUZZLE_COMPLETE",
        permit_id=str(old.permit.id),
    )


def test_alignment_round_trip_never_restores_any_old_reference(script):
    state = permitted(script)
    old = state.puzzles.s05
    reject(state, script, "a", "set_platform", "NO_STATE_CHANGE", track="track_2")
    wrong = run(state, script, "a", "set_platform", track="track_1").state
    reject(wrong, script, "a", "inspect_platform_clearance", "WRONG_TRACK")
    state = run(wrong, script, "a", "set_platform", track="track_2").state
    approach = state.puzzles.s05
    assert approach.track_rev == old.track_rev + 2
    assert approach.drive_power_rev == old.drive_power_rev
    assert not approach.active_evidence()
    assert {item.id for item in approach.history} == {
        item.id for item in old.active_evidence()
    }
    for actor, kind, param, evidence in (
        ("a", "lock_platform_alignment", "clearance_id", old.clearance),
        ("b", "confirm_approach_check", "lock_id", old.lock),
        ("b", "dispatch_train", "permit_id", old.permit),
    ):
        reject(
            state, script, actor, kind, "EVIDENCE_STALE", **{param: str(evidence.id)}
        )
    state = run(state, script, "a", "inspect_platform_clearance").state
    assert state.puzzles.s05.clearance.id != old.clearance.id
    reject(state, script, "a", "inspect_platform_clearance", "NO_STATE_CHANGE")


def test_power_round_trip_preserves_alignment_and_demands_a_new_permit(script):
    state = permitted(script)
    old = state.puzzles.s05
    args = {"lock_id": str(old.lock.id)}
    reject(state, script, "b", "confirm_approach_check", "NO_STATE_CHANGE", **args)
    off = run(state, script, "b", "allocate_power", **(DRIVE | {"lamp": False})).state
    reject(off, script, "b", "confirm_approach_check", "PRECONDITION_NOT_MET", **args)
    state = run(off, script, "b", "allocate_power", **DRIVE).state
    changed = state.puzzles.s05
    assert changed.drive_power_rev == old.drive_power_rev + 2
    assert (changed.track_rev, changed.clearance, changed.lock) == (
        old.track_rev,
        old.clearance,
        old.lock,
    )
    assert changed.permit is None and [item.id for item in changed.history] == [
        old.permit.id
    ]
    reject(
        state,
        script,
        "b",
        "dispatch_train",
        "EVIDENCE_STALE",
        permit_id=str(old.permit.id),
    )
    fresh = run(state, script, "b", "confirm_approach_check", **args).state
    assert fresh.puzzles.s05.permit.id != old.permit.id


def test_wrong_scope_rejected_and_server_owned_gauge_fails_closed(script, monkeypatch):
    state = permitted(script)
    approach = state.puzzles.s05
    checks = [
        ("a", "lock_platform_alignment", "clearance_id", approach.clearance),
        ("b", "confirm_approach_check", "lock_id", approach.lock),
        ("b", "dispatch_train", "permit_id", approach.permit),
    ]
    for role, kind, field, proof in checks:
        for foreign in (
            scope(state, "foreign_save").model_copy(
                update={"accepted_version": proof.accepted_version}
            ),
            scope(state).model_copy(
                update={
                    "script_version": "1.3.0",
                    "accepted_version": proof.accepted_version,
                }
            ),
        ):
            reject(
                state,
                script,
                role,
                kind,
                "EVIDENCE_STALE",
                **{field: str(foreign.id_for(proof.kind))},
            )
        reject(
            state,
            script,
            "b" if role == "a" else "a",
            kind,
            "ROLE_FORBIDDEN",
            **{field: str(proof.id)},
        )
    source = script.model_dump() | {
        "starline_approach": script.starline_approach.model_dump()
        | {"platform_edge_mm": 135}
    }
    with pytest.raises(ValidationError, match="reachable clearance"):
        ScriptVersion.model_validate(source)

    monkeypatch.setattr(starline_approach, "_read_gauge", lambda state, script: 1)
    reject(
        aligned(script),
        script,
        "a",
        "inspect_platform_clearance",
        "PLATFORM_CLEARANCE_FAILED",
    )
    reject(
        state,
        script,
        "a",
        "lock_platform_alignment",
        "PLATFORM_CLEARANCE_FAILED",
        clearance_id=str(approach.clearance.id),
    )
    reject(
        state,
        script,
        "b",
        "dispatch_train",
        "PLATFORM_CLEARANCE_FAILED",
        permit_id=str(approach.permit.id),
    )


def test_r1_serialized_boarding_and_arrival_remain_readable(script):
    data = script.model_dump(exclude={"starline_approach"})
    data["facts"] = tuple(
        fact for fact in data["facts"] if fact["id"] != STATION_CROSSCHECK_FACT
    )
    data["actions"] = tuple(
        action | {"parameters": ()} if action["kind"] == "dispatch_train" else action
        for action in data["actions"]
        if action["kind"] not in STARLINE_APPROACH_ACTIONS
    )
    legacy = ScriptVersion.model_validate(data)
    old = run(signaled(legacy), legacy, "a", "set_platform", track="track_2").state
    boarding = GameState.model_validate_json(old.model_dump_json())
    assert validate_state(boarding, script) == old
    reject(
        boarding,
        script,
        "b",
        "dispatch_train",
        "STATION_SIGNAL_NOT_CROSSCHECKED",
        permit_id=str(scope(boarding).id_for(starline_approach.ApproachPermit.kind)),
    )
    assert run(boarding, script, "a", "verify_station_signal", **OPTICS).state.fact(
        STATION_CROSSCHECK_FACT
    )
    arrived = GameState.model_validate_json(
        run(old, legacy, "b", "dispatch_train").state.model_dump_json()
    )
    assert validate_state(arrived, script) == arrived
    assert project_save(arrived, script, "b").scene_id == "decision"
    result = apply_command(
        arrived,
        script,
        "a",
        {"kind": "vote_ending", "args": {"choice": "return_station"}},
    )
    assert result.state.puzzles.s05.dispatched is None
