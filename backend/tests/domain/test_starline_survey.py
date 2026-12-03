from pathlib import Path
from uuid import uuid5, NAMESPACE_URL

import pytest
from pydantic import ValidationError

from tests.domain.test_starline import TRACE
from tests.domain.test_starline_echo import reject, run, scope, stage
from twoworlds.content import loader
from twoworlds.content.schema import ParameterDefinition, ScriptVersion
from twoworlds.domain.engine import apply_command
from twoworlds.domain.errors import DomainError
from twoworlds.domain.mechanics import starline_survey
from twoworlds.domain.projection import project_save
from twoworlds.domain.puzzles import EvidenceKind


@pytest.fixture
def script():
    return loader.ScriptLoader(Path(loader.__file__).parent / "scripts").load(
        "starline", "1.2.0"
    )


def prepared(script):
    state = run(stage(script), script, "a", "set_echo_baffle", position="damped").state
    return run(state, script, "b", "capture_echo_profile").state


def mark(state, script, key="main_pin"):
    return run(state, script, "a", "mark_track_reference", marker_key=key).state


def start(state, script):
    batch = state.puzzles.s03.batch
    return run(
        state,
        script,
        "b",
        "start_track_survey",
        replace_batch_id=str(batch.id) if batch else None,
    ).state


def take(state, script, sample_type, aim):
    return run(
        state,
        script,
        "b",
        "take_track_sample",
        survey_batch_id=str(state.puzzles.s03.batch.id),
        sample_type=sample_type,
        aim=aim,
    ).state


def references(state):
    survey = state.puzzles.s03
    return dict(
        survey_batch_id=str(survey.batch.id),
        reference_id=str(survey.reference.id),
        near_sample_id=str(survey.near.id),
        far_sample_id=str(survey.far.id),
    )


def collect(state, script, aim="bridge_anchor"):
    state = take(start(state, script), script, "near", "near_anchor")
    return take(state, script, "far", aim)


def verified(script):
    state = collect(mark(prepared(script), script), script)
    return run(state, script, "b", "verify_track_samples", **references(state)).state


@pytest.mark.parametrize("marker_first", [True, False])
def test_complete_chain_with_both_marker_orders(script, marker_first):
    state = prepared(script)
    s02 = state.puzzles.s02.verified
    initial_rev = state.puzzles.s03.survey_rev
    if marker_first:
        state = mark(state, script)
    state = take(start(state, script), script, "near", "near_anchor")
    original = state.puzzles.s03
    if not marker_first:
        state = mark(state, script)
    assert state.puzzles.s03.near == original.near
    assert state.puzzles.s03.batch == original.batch
    assert state.puzzles.s03.survey_rev == initial_rev
    if marker_first:
        assert original.batch.reference_id == original.reference.id
    else:
        assert original.batch.reference_id is None
        assert (
            state.puzzles.s03.reference.accepted_version
            > original.near.accepted_version
        )
    state = take(state, script, "far", "bridge_anchor")
    survey = state.puzzles.s03
    assert survey.far.reference_id == survey.reference.id
    assert survey.near.id != survey.far.id
    assert survey.far.id == scope(state).model_copy(
        update={"accepted_version": state.version}
    ).id_for(EvidenceKind.FAR_SAMPLE)
    state = run(state, script, "b", "verify_track_samples", **references(state)).state
    assert starline_survey.phase(state.puzzles.s03) == "verified"
    for role in ("a", "b"):
        view = project_save(state, script, role).personal.starline_survey
        assert view.segment is None
    proof = state.puzzles.s03.verification
    result = run(state, script, "b", "scan_track", verification_id=str(proof.id))
    state = result.state
    published = state.puzzles.s03.published
    assert published.accepted_version == 12
    assert published.segment == "bridge_2" and published.verification == proof
    assert len(published.evidence()) == 5 and not state.puzzles.s03.active_evidence()
    assert sum(item.subject_id == "track_scanned" for item in result.events) == 1
    reject(
        state,
        script,
        "b",
        "scan_track",
        "PUZZLE_COMPLETE",
        verification_id=str(proof.id),
    )
    reject(
        state, script, "a", "mark_track_reference", "PUZZLE_COMPLETE", marker_key=None
    )
    reject(state, script, "a", "install_rail", "INVALID_ARGUMENTS", segment="bridge_1")
    state = run(state, script, "a", "install_rail", segment=published.segment).state
    assert (
        state.scene_id == "boarding"
        and state.puzzles.s03.installed.accepted_version == 13
    )
    assert state.puzzles.s02.verified == s02
    reject(state, script, "a", "set_echo_gate", "ACTION_UNAVAILABLE", position="west")
    reject(
        state,
        script,
        "b",
        "dispatch_train",
        "SIGNAL_NOT_CONFIRMED",
        permit_id=str(scope(state).id_for(EvidenceKind.PERMIT)),
    )


@pytest.mark.parametrize(
    ("key", "far", "code"),
    [
        ("main_pin", "far_edge", "TRACK_NO_OVERLAP"),
        ("crossbeam_pin", "bridge_anchor", "TRACK_OVERLAP_AMBIGUOUS"),
        ("service_pin", "bridge_anchor", "TRACK_POSITION_UNCONFIRMED"),
    ],
)
def test_failed_intersections_can_recover_and_do_not_consume_evidence(
    script, key, far, code
):
    state = collect(mark(prepared(script), script, key), script, far)
    reject(state, script, "b", "verify_track_samples", code, **references(state))
    old = state.puzzles.s03
    state = start(state, script)
    survey = state.puzzles.s03
    assert survey.batch.id != old.batch.id and survey.reference == old.reference
    assert survey.near is survey.far is survey.verification is None
    if key != "main_pin":
        state = mark(state, script)
        assert state.puzzles.s03.batch is None
        state = start(state, script)
    state = take(
        take(state, script, "near", "near_anchor"), script, "far", "bridge_anchor"
    )
    assert (
        run(
            state, script, "b", "verify_track_samples", **references(state)
        ).state.puzzles.s03.verification.segment
        == "bridge_2"
    )


@pytest.mark.parametrize(
    ("role", "kind", "args", "code"),
    [
        ("a", "start_track_survey", {"replace_batch_id": None}, "ROLE_FORBIDDEN"),
        ("b", "mark_track_reference", {"marker_key": "main_pin"}, "ROLE_FORBIDDEN"),
        ("b", "install_rail", {"segment": "bridge_2"}, "ROLE_FORBIDDEN"),
        ("b", "start_track_survey", {}, "INVALID_ARGUMENTS"),
        ("b", "start_track_survey", {"replace_batch_id": "null"}, "INVALID_ARGUMENTS"),
        ("a", "mark_track_reference", {"marker_key": None}, "NO_STATE_CHANGE"),
        (
            "a",
            "mark_track_reference",
            {"marker_key": "platform_glass"},
            "TRACK_REFERENCE_UNSUITABLE",
        ),
        ("a", "mark_track_reference", {"marker_key": "bridge_2"}, "INVALID_ARGUMENTS"),
        ("a", "install_rail", {"segment": "bridge_2"}, "TRACK_NOT_SCANNED"),
        ("b", "scan_track", {}, "INVALID_ARGUMENTS"),
    ],
)
def test_permissions_parameters_and_publication_gates(script, role, kind, args, code):
    reject(prepared(script), script, role, kind, code, **args)


@pytest.mark.parametrize("commands", [(), TRACE[:1], TRACE[:2], TRACE[:4]])
def test_s03_requires_both_discoveries_and_real_s02_capture(script, commands):
    state = stage(script, commands)
    reject(
        state,
        script,
        "a",
        "mark_track_reference",
        "TRACK_SURVEY_NOT_READY",
        marker_key="main_pin",
    )
    reject(
        state,
        script,
        "b",
        "start_track_survey",
        "TRACK_SURVEY_NOT_READY",
        replace_batch_id=None,
    )


def test_sampling_respects_order_and_rejects_invalid_aim(script):
    state = start(prepared(script), script)
    batch_id = str(state.puzzles.s03.batch.id)
    base = {"survey_batch_id": batch_id}
    reject(
        state,
        script,
        "b",
        "take_track_sample",
        "TRACK_NEAR_REQUIRED",
        **base,
        sample_type="far",
        aim="bridge_anchor",
    )
    reject(
        state,
        script,
        "b",
        "take_track_sample",
        "TRACK_SAMPLE_UNREADABLE",
        **base,
        sample_type="near",
        aim="near_glare",
    )
    reject(
        state,
        script,
        "b",
        "take_track_sample",
        "INVALID_ARGUMENTS",
        **base,
        sample_type="near",
        aim="far_edge",
    )
    reject(
        state,
        script,
        "b",
        "take_track_sample",
        "INVALID_ARGUMENTS",
        **base,
        sample_type="near",
        aim="near_anchor",
        segments=["bridge_2"],
    )
    state = take(state, script, "near", "near_anchor")
    reject(
        state,
        script,
        "b",
        "take_track_sample",
        "TRACK_REFERENCE_REQUIRED",
        **base,
        sample_type="far",
        aim="bridge_anchor",
    )
    reject(
        state,
        script,
        "b",
        "take_track_sample",
        "NO_STATE_CHANGE",
        **base,
        sample_type="near",
        aim="near_anchor",
    )


def test_replacement_and_forged_cross_batch_cross_save_references(script):
    state = collect(mark(prepared(script), script), script)
    ids = references(state)
    reject(
        state,
        script,
        "b",
        "verify_track_samples",
        "EVIDENCE_STALE",
        **(ids | {"far_sample_id": ids["near_sample_id"]}),
    )
    reject(
        state,
        script,
        "b",
        "start_track_survey",
        "EVIDENCE_STALE",
        replace_batch_id=None,
    )
    forged = str(uuid5(NAMESPACE_URL, "other-survey"))
    reject(
        state,
        script,
        "b",
        "verify_track_samples",
        "EVIDENCE_STALE",
        **(ids | {"survey_batch_id": forged}),
    )
    with pytest.raises(DomainError, match="证据不可用"):
        apply_command(
            state,
            script,
            "b",
            {"kind": "verify_track_samples", "args": ids},
            evidence_context=scope(state, "other_save"),
        )
    newer = start(state, script)
    newer = take(
        take(newer, script, "near", "near_anchor"), script, "far", "bridge_anchor"
    )
    reject(
        newer,
        script,
        "b",
        "verify_track_samples",
        "EVIDENCE_STALE",
        **(references(newer) | {"near_sample_id": ids["near_sample_id"]}),
    )


@pytest.mark.parametrize(
    ("role", "kind", "off", "on"),
    [
        ("a", "set_echo_gate", {"position": "west"}, {"position": "east"}),
        ("a", "set_echo_baffle", {"position": "stowed"}, {"position": "damped"}),
        (
            "b",
            "allocate_power",
            {"engine": False, "sonar": False, "lamp": True},
            {"engine": False, "sonar": True, "lamp": True},
        ),
    ],
)
def test_configuration_round_trip_invalidates_only_temporaries(
    script, role, kind, off, on
):
    state = verified(script)
    s02 = state.puzzles.s02.verified
    proof = str(state.puzzles.s03.verification.id)
    revision = state.puzzles.s03.survey_rev
    state = run(state, script, role, kind, **off).state
    reject(
        state,
        script,
        "b",
        "start_track_survey",
        "TRACK_SURVEY_NOT_READY",
        replace_batch_id=None,
    )
    state = run(state, script, role, kind, **on).state
    assert (
        state.puzzles.s03.survey_rev == revision + 2
        and state.puzzles.s02.verified == s02
    )
    assert not state.puzzles.s03.active_evidence()
    reject(state, script, "b", "scan_track", "EVIDENCE_STALE", verification_id=proof)
    assert start(state, script).puzzles.s03.batch


def test_reference_change_revokes_batch_and_publication_survives_later_configuration(
    script,
):
    state = verified(script)
    revision = state.puzzles.s03.survey_rev
    state = mark(state, script, "crossbeam_pin")
    assert (
        state.puzzles.s03.survey_rev == revision + 1 and state.puzzles.s03.batch is None
    )
    state = mark(state, script, None)
    assert (
        state.puzzles.s03.survey_rev == revision + 2
        and state.puzzles.s03.reference is None
    )

    state = verified(script)
    state = run(
        state,
        script,
        "b",
        "scan_track",
        verification_id=str(state.puzzles.s03.verification.id),
    ).state
    published = state.puzzles.s03.published
    state = run(state, script, "a", "set_echo_gate", position="west").state
    assert state.puzzles.s03.published == published
    assert (
        project_save(state, script, "a").personal.starline_survey.segment == "bridge_2"
    )
    assert (
        run(state, script, "a", "install_rail", segment="bridge_2").state.scene_id
        == "boarding"
    )


@pytest.mark.parametrize(
    "invalid",
    [
        "duplicate_marker",
        "duplicate_aim",
        "no_valid_anchor",
        "nullable_removed",
        "wrong_publication",
    ],
)
def test_invalid_script_measurement_paths_and_action_contract_are_rejected(
    script, invalid
):
    raw = script.model_dump(mode="json")
    survey = raw["starline_s03"]
    if invalid == "duplicate_marker":
        survey["markers"][0]["key"] = survey["markers"][1]["key"]
    elif invalid == "duplicate_aim":
        survey["near_aims"][1] = survey["near_aims"][0]
    elif invalid == "no_valid_anchor":
        survey["markers"][0]["anchor_segments"] = ["bridge_1"]
    elif invalid == "wrong_publication":
        next(a for a in raw["actions"] if a["kind"] == "scan_track")["effects"][1][
            "value"
        ] = "bridge_1"
    else:
        next(a for a in raw["actions"] if a["kind"] == "start_track_survey")[
            "parameters"
        ][0].pop("nullable")
    with pytest.raises(ValidationError):
        ScriptVersion.model_validate(raw)


def test_nullable_does_not_add_null_to_other_parameters():
    raw = {"id": "reference", "value_type": "string", "max_length": 36}
    assert "nullable" not in ParameterDefinition.model_validate(raw).model_dump()
    assert ParameterDefinition.model_validate(raw | {"nullable": True}).nullable is True


BOARDING_POWER = {"engine": True, "sonar": False, "lamp": True}


def boarded(script):
    state = verified(script)
    proof = state.puzzles.s03.verification.id
    state = run(state, script, "b", "scan_track", verification_id=str(proof)).state
    return run(state, script, "a", "install_rail", segment="bridge_2").state


def kinds(state, script, role):
    return {item.kind for item in project_save(state, script, role).available_actions}


@pytest.mark.parametrize("ending", ["rescue_detour", "return_station"])
def test_installed_survey_reaches_one_shared_ending(script, ending):
    state = boarded(script)
    echo_id = state.puzzles.s02.verified.sample.id
    published = state.puzzles.s03.published
    installed = state.puzzles.s03.installed
    assert state.scene_id == "boarding" and state.fact("signal_confirmed") is False
    state = run(
        state, script, "b", "allocate_power", engine=False, sonar=True, lamp=False
    ).state
    reject(state, script, "b", "confirm_signal", "SIGNAL_UNAVAILABLE")
    reject(
        state,
        script,
        "b",
        "allocate_power",
        "POWER_BUDGET_EXCEEDED",
        engine=True,
        sonar=True,
        lamp=True,
    )
    reject(state, script, "a", "allocate_power", "ROLE_FORBIDDEN", **BOARDING_POWER)
    reject(state, script, "a", "confirm_signal", "ROLE_FORBIDDEN")
    reject(state, script, "b", "set_platform", "ROLE_FORBIDDEN", track="track_2")
    reject(state, script, "a", "dispatch_train", "ROLE_FORBIDDEN")
    reject(state, script, "a", "set_platform", "SIGNAL_NOT_CONFIRMED", track="track_2")
    assert "confirm_signal" not in kinds(state, script, "a")
    assert "set_platform" not in kinds(state, script, "b")
    assert "dispatch_train" not in kinds(state, script, "a")

    state = run(state, script, "b", "allocate_power", **BOARDING_POWER).state
    assert state.version > 0 and power_unchanged(state) == (True, False, True)
    state = run(state, script, "b", "confirm_signal").state
    assert state.fact("confirmed_signal") == "blue_double_flash"
    assert "set_platform" not in kinds(state, script, "a")
    assert "dispatch_train" not in kinds(state, script, "b")
    state = run(
        state,
        script,
        "a",
        "verify_station_signal",
        shade="glass_panel",
        marks="double_mark",
    ).state
    assert "set_platform" in kinds(state, script, "a")
    state = run(state, script, "a", "set_platform", track="track_1").state
    reject(state, script, "a", "inspect_platform_clearance", "WRONG_TRACK")
    assert state.device("platform", "track") == "track_1"
    state = run(state, script, "a", "set_platform", track="track_2").state
    state = run(state, script, "a", "inspect_platform_clearance").state
    state = run(
        state,
        script,
        "a",
        "lock_platform_alignment",
        clearance_id=str(state.puzzles.s05.clearance.id),
    ).state
    lock_id = str(state.puzzles.s05.lock.id)
    dim = run(
        state, script, "b", "allocate_power", engine=False, sonar=False, lamp=True
    ).state
    reject(
        dim,
        script,
        "b",
        "confirm_approach_check",
        "PRECONDITION_NOT_MET",
        lock_id=lock_id,
    )
    assert dim.fact("signal_confirmed") is True and dim.scene_id == "boarding"
    state = run(dim, script, "b", "allocate_power", **BOARDING_POWER).state
    state = run(state, script, "b", "confirm_approach_check", lock_id=lock_id).state
    assert "dispatch_train" in kinds(state, script, "b")
    state = run(
        state, script, "b", "dispatch_train", permit_id=str(state.puzzles.s05.permit.id)
    ).state
    assert (
        state.scene_id == "decision"
        and state.fact("train_dispatched") is True
        and state.completed is False
        and state.puzzles.s05.dispatched.accepted_version == state.version
    )

    other = "return_station" if ending == "rescue_detour" else "rescue_detour"
    pending = run(state, script, "a", "vote_ending", choice=ending).state
    assert pending.scene_id == "decision" and pending.completed is False
    assert [item.ending_id for item in pending.votes] == [ending]
    split = run(pending, script, "b", "vote_ending", choice=other).state
    assert split.completed is False and split.scene_id == "decision"
    reject(split, script, "a", "vote_ending", "NO_STATE_CHANGE", choice=ending)
    done = run(split, script, "b", "vote_ending", choice=ending).state
    assert (
        done.scene_id == "completed"
        and done.completed is True
        and done.ending_id == ending
        and done.fact("ending_id") == ending
        and done.fact("completed") is True
    )
    reject(done, script, "a", "vote_ending", "SAVE_COMPLETED", choice=other)
    reject(done, script, "b", "allocate_power", "SAVE_COMPLETED", **BOARDING_POWER)
    assert done.puzzles.s02.verified.sample.id == echo_id
    assert done.puzzles.s03.published == published
    assert done.puzzles.s03.installed == installed
    assert kinds(done, script, "a") == kinds(done, script, "b") == set()
    for role, hidden, device in (
        ("a", "列车功率板", "power_panel"),
        ("b", "站台检修记录", "platform"),
    ):
        view = project_save(done, script, role).model_dump(mode="json")
        assert view["scene_id"] == "completed" and view["completed"] is True
        assert view["public"]["ending"] == ending
        assert hidden not in str(view)
        assert device not in view["personal"]["devices"]


def power_unchanged(state):
    return tuple(
        state.device("power_panel", key) for key in ("engine", "sonar", "lamp")
    )
