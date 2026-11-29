from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.domain.test_puzzle_foundation import survey
from tests.domain.test_starline import TRACE
from twoworlds.content import loader
from twoworlds.content.schema import ScriptVersion
from twoworlds.domain.engine import apply_command, create_initial_state, validate_state
from twoworlds.domain.errors import DomainError
from twoworlds.domain.projection import project_save
from twoworlds.domain.puzzles import (
    EvidenceContext,
    EvidenceKind,
    SurveyState,
    require_current_evidence,
    validate_puzzle_scope,
)


@pytest.fixture
def script():
    return loader.ScriptLoader(Path(loader.__file__).parent / "scripts").load(
        "starline", "1.1.0"
    )


def scope(state, save_id="save_a"):
    return EvidenceContext(
        save_id=save_id,
        script_id=state.script_id,
        script_version=state.script_version,
        accepted_version=state.version + 1,
    )


def run(state, script, role, kind, **args):
    return apply_command(
        state, script, role, {"kind": kind, "args": args}, evidence_context=scope(state)
    )


def stage(script, steps=TRACE[:4]):
    state = create_initial_state(script)
    for role, kind, args in steps:
        state = run(state, script, role, kind, **args).state
    return state


def reject(state, script, role, kind, expected, **args):
    before = state.model_dump_json()
    with pytest.raises(DomainError) as error:
        run(state, script, role, kind, **args)
    assert error.value.code == expected
    assert state.model_dump_json() == before


def change(state, script, position):
    return run(state, script, "a", "set_echo_baffle", position=position).state


def complete(script):
    return run(
        change(stage(script), script, "damped"), script, "b", "capture_echo_profile"
    )


def test_valid_capture_binds_typed_proof_to_save_and_version(script):
    original = stage(script)
    assert original.puzzles.s03.survey_rev == 2
    state = change(original, script, "damped")
    assert state.puzzles.s03.survey_rev == 3
    assert not state.fact("echo_profile_verified")
    result = run(state, script, "b", "capture_echo_profile")
    final = result.state
    verified = final.puzzles.s02.verified
    sample = verified.sample
    assert final.version == sample.accepted_version == verified.accepted_version == 6
    assert sample.id == scope(state).id_for(EvidenceKind.ECHO_PROFILE)
    assert (sample.role, sample.script_version, sample.survey_rev) == ("b", "1.1.0", 3)
    assert (
        sample.echo_gate,
        sample.baffle,
        sample.sonar,
        sample.engine,
        sample.lamp,
    ) == (
        "east",
        "damped",
        True,
        False,
        True,
    )
    assert sample.samples == script.starline_s02.settings[2].samples
    assert final.fact("echo_profile_verified")
    assert final.puzzles.s03.survey_rev == state.puzzles.s03.survey_rev
    assert [(item.audience, item.subject_id) for item in result.events] == [
        ("public", "echo_profile_verified")
    ]
    validate_puzzle_scope(scope(final), final.puzzles)
    with pytest.raises(ValueError, match="evidence scope"):
        validate_puzzle_scope(scope(final, "save_other"), final.puzzles)
    forged = final.puzzles.model_dump()
    forged["s02"]["verified"]["sample"]["id"] = scope(state).id_for(
        EvidenceKind.NEAR_SAMPLE
    )
    with pytest.raises(ValueError, match="evidence scope"):
        validate_puzzle_scope(scope(final), type(final.puzzles).model_validate(forged))


@pytest.mark.parametrize(
    ("position", "shape", "error"),
    [
        ("stowed", "reflection", "ECHO_PROFILE_REFLECTION"),
        ("crosswise", "unreadable", "ECHO_PROFILE_UNREADABLE"),
    ],
)
def test_b_can_observe_wrong_profiles_without_committing(
    script, position, shape, error
):
    state = stage(script)
    if position != "stowed":
        state = change(state, script, position)
    view = project_save(state, script, "b").personal.starline_echo
    assert view.shape == shape and len(view.samples) == 9
    assert not view.verified
    reject(state, script, "b", "capture_echo_profile", error)
    assert state.puzzles.s02.verified is None
    state = change(state, script, "damped")
    assert run(state, script, "b", "capture_echo_profile").state.fact(
        "echo_profile_verified"
    )


@pytest.mark.parametrize(
    ("role", "kind", "args", "error"),
    [
        ("b", "set_echo_baffle", {"position": "damped"}, "ROLE_FORBIDDEN"),
        ("a", "capture_echo_profile", {}, "ROLE_FORBIDDEN"),
        ("a", "set_echo_baffle", {"position": True}, "INVALID_ARGUMENTS"),
        ("a", "set_echo_baffle", {"position": "nonexistent"}, "INVALID_ARGUMENTS"),
        ("a", "set_echo_baffle", {"position": "stowed"}, "NO_STATE_CHANGE"),
        (
            "b",
            "capture_echo_profile",
            {"profile_type": "track_peak"},
            "INVALID_ARGUMENTS",
        ),
        (
            "b",
            "capture_echo_profile",
            {"echo_profile_verified": True},
            "INVALID_ARGUMENTS",
        ),
        ("b", "capture_echo_profile", {"evidence_id": "bypass"}, "INVALID_ARGUMENTS"),
        (
            "a",
            "set_echo_baffle",
            {"position": "damped", "shape": "track_peak"},
            "INVALID_ARGUMENTS",
        ),
        (
            "b",
            "allocate_power",
            {"engine": True, "sonar": True, "lamp": False},
            "POWER_BUDGET_EXCEEDED",
        ),
    ],
)
def test_permissions_parameters_and_same_position_do_not_write(
    script, role, kind, args, error
):
    reject(stage(script), script, role, kind, error, **args)


@pytest.mark.parametrize(
    ("role", "kind", "args"),
    [
        ("a", "set_echo_baffle", {"position": "damped"}),
        ("b", "capture_echo_profile", {}),
    ],
)
def test_unread_personal_record_blocks_action(script, role, kind, args):
    reject(stage(script, ()), script, role, kind, "CLUE_NOT_DISCOVERED", **args)


@pytest.mark.parametrize(
    ("role", "kind", "args"),
    [
        ("a", "set_echo_gate", {"position": "closed"}),
        ("b", "allocate_power", {"engine": False, "sonar": False, "lamp": True}),
        ("b", "allocate_power", {"engine": True, "sonar": False, "lamp": True}),
    ],
)
def test_capture_requires_real_live_survey_conditions(script, role, kind, args):
    state = change(stage(script), script, "damped")
    state = run(state, script, role, kind, **args).state
    reject(state, script, "b", "capture_echo_profile", "ECHO_PROFILE_UNREADABLE")


def test_closed_gate_blocks_baffle_and_missing_a_prerequisite_blocks_capture(script):
    state = stage(script, TRACE[:2])
    reject(
        state,
        script,
        "a",
        "set_echo_baffle",
        "ECHO_BAFFLE_UNAVAILABLE",
        position="damped",
    )
    state = stage(script, (TRACE[1], TRACE[3]))
    reject(state, script, "b", "capture_echo_profile", "ECHO_PROFILE_UNREADABLE")


def test_configuration_changes_preserve_completion_and_block_legacy_shortcut(script):
    state = complete(script).state
    proof = state.puzzles.s02.verified
    reject(state, script, "b", "capture_echo_profile", "ECHO_PROFILE_ALREADY_VERIFIED")
    for role, kind, args in (TRACE[4], TRACE[5]):
        reject(state, script, role, kind, "ACTION_UNAVAILABLE", **args)
    for role, kind, args in (
        ("a", "set_echo_baffle", {"position": "crosswise"}),
        ("a", "set_echo_baffle", {"position": "damped"}),
        ("a", "set_echo_gate", {"position": "closed"}),
        ("b", "allocate_power", {"engine": True, "sonar": False, "lamp": True}),
    ):
        before = state.puzzles.s03.survey_rev
        state = run(state, script, role, kind, **args).state
        assert state.puzzles.s03.survey_rev == before + 1
        assert (
            state.fact("echo_profile_verified") and state.puzzles.s02.verified == proof
        )


def test_baffle_round_trip_invalidates_all_temporary_s03_evidence(script):
    state = complete(script).state
    # Exercise the existing S03 evidence storage without activating any S03 gameplay.
    raw = survey().model_dump()
    initial_rev = state.puzzles.s03.survey_rev
    raw["survey_rev"] = initial_rev
    for key in ("batch", "reference", "near", "far", "verification"):
        raw[key]["survey_rev"] = initial_rev
    initial = SurveyState.model_validate(raw)
    state = state.model_copy(
        update={"puzzles": state.puzzles.model_copy(update={"s03": initial})}
    )
    for position in ("crosswise", "damped"):
        state = change(state, script, position)
        assert not state.puzzles.s03.active_evidence()
        assert state.fact("echo_profile_verified")
    assert state.puzzles.s03.survey_rev == initial_rev + 2
    assert {item.id for item in state.puzzles.s03.history} == {
        item.id for item in initial.active_evidence()
    }
    with pytest.raises(DomainError, match="证据不可用"):
        require_current_evidence(
            scope(state),
            state.puzzles,
            initial.batch.id,
            EvidenceKind.SURVEY_BATCH,
            issuer="b",
        )


@pytest.mark.parametrize(
    "change_content",
    ["duplicate_peak", "incorrect_samples", "initial_peak", "missing_position"],
)
def test_content_rejects_invalid_or_unreachable_profiles(script, change_content):
    raw = script.model_dump(mode="json")
    settings = raw["starline_s02"]["settings"]
    baffle = next(device for device in raw["devices"] if device["id"] == "echo_baffle")
    if change_content == "duplicate_peak":
        settings[0].update(shape="track_peak", samples=settings[2]["samples"])
    elif change_content == "incorrect_samples":
        settings[2]["samples"] = [65] * 9
    elif change_content == "initial_peak":
        baffle["fields"][0]["initial_value"] = "damped"
    else:
        baffle["fields"][0]["choices"].remove("crosswise")
    with pytest.raises(ValidationError):
        ScriptVersion.model_validate(raw)


def test_unbacked_world_fact_cannot_be_loaded(script):
    raw = stage(script).model_dump()
    raw["facts"] = tuple(
        item | {"value": True} if item["id"] == "echo_profile_verified" else item
        for item in raw["facts"]
    )
    from twoworlds.domain.models import GameState

    with pytest.raises(DomainError) as error:
        validate_state(GameState.model_validate(raw), script)
    assert error.value.code == "INVALID_STATE"
