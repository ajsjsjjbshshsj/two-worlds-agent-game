"""S03 verifies two authorized measurements against the current Starline survey."""

from typing import Literal

from pydantic import TypeAdapter, ValidationError

from twoworlds.content.schema import (
    ActionDefinition,
    Role,
    ScriptVersion,
    SURVEY_EVIDENCE_ACTIONS,
    SurveyMarkerDefinition,
)

from ..errors import DomainError
from ..models import DomainEvent, GameState
from ..puzzles import (
    Evidence,
    EvidenceContext,
    EvidenceId,
    FarSample,
    Milestone,
    NearSample,
    SurveyBatch,
    SurveyState,
    TrackPublication,
    TrackReference,
    TrackVerification,
    require_current_evidence,
)
from . import common, starline_echo

SurveyAction = Literal[
    "mark_track_reference",
    "start_track_survey",
    "take_track_sample",
    "verify_track_samples",
    "scan_track",
    "install_rail",
]
SurveyPhase = Literal[
    "no_batch", "collecting", "ready_to_verify", "verified", "published", "installed"
]
COMMANDS = SURVEY_EVIDENCE_ACTIONS | {"scan_track", "install_rail"}
_ID = TypeAdapter(EvidenceId)


def ready(state: GameState, script: ScriptVersion) -> bool:
    if state.scene_id != "survey" or not starline_echo.current(state).verified:
        return False
    readout = starline_echo.readout(state, script)
    return readout is not None and readout.shape == "track_peak"


def phase(survey: SurveyState) -> SurveyPhase:
    if survey.installed:
        return "installed"
    if survey.published:
        return "published"
    if survey.verification:
        return "verified"
    if survey.far:
        return "ready_to_verify"
    if survey.batch:
        return "collecting"
    return "no_batch"


def available_commands(
    state: GameState, script: ScriptVersion, role: Role
) -> tuple[SurveyAction, ...]:
    survey = state.puzzles.s03
    if survey.installed:
        return ()
    if survey.published:
        return ("install_rail",) if role == "a" else ()
    if not ready(state, script):
        return ()
    if role == "a":
        return ("mark_track_reference",)

    commands: list[SurveyAction] = ["start_track_survey"]
    if survey.verification:
        commands.append("scan_track")
    elif survey.far:
        commands.append("verify_track_samples")
    elif survey.batch and (survey.near is None or survey.reference is not None):
        commands.append("take_track_sample")
    return tuple(commands)


def _marker(script: ScriptVersion, key: str) -> SurveyMarkerDefinition | None:
    return next(
        (marker for marker in script.starline_s03.markers if marker.key == key), None
    )


def _near_segments(script: ScriptVersion, aim: str):
    return next(
        item.segments for item in script.starline_s03.near_aims if item.key == aim
    )


def _far_segments(script: ScriptVersion, reference: TrackReference, aim: str):
    if aim == "far_edge":
        return script.starline_s03.far_edge_segments
    return _marker(script, reference.marker_key).anchor_segments


def validate_invariants(state: GameState, script: ScriptVersion) -> None:
    survey = state.puzzles.s03
    proof = starline_echo.current(state).verified
    active = survey.active_evidence()
    # Installation keeps the S02/S03 proof. Later boarding, decision and
    # completion scenes are the same save, not a new survey.
    scenes = (
        {"boarding", "decision", "completed"}
        if survey.installed is not None
        else {"survey"}
    )
    if (
        state.fact("track_scanned") is not (survey.published is not None)
        or state.fact("rail_installed") is not (survey.installed is not None)
        or state.scene_id not in scenes
        or (active and not ready(state, script))
        or (survey.published is not None and proof is None)
        or (
            active
            and any(item.accepted_version <= proof.accepted_version for item in active)
        )
    ):
        raise DomainError("INVALID_STATE")
    evidence = (*survey.records(), *survey.consumed_evidence())
    reference = next(
        (item for item in evidence if isinstance(item, TrackReference)), None
    )
    if reference is not None:
        marker = _marker(script, reference.marker_key)
        if marker is None or not marker.anchor_segments:
            raise DomainError("INVALID_STATE")
    for item in evidence:
        if isinstance(item, NearSample) and item.segments != _near_segments(
            script, item.aim
        ):
            raise DomainError("INVALID_STATE")
        if isinstance(item, FarSample) and item.segments != _far_segments(
            script, reference, item.aim
        ):
            raise DomainError("INVALID_STATE")
        if proof is None or item.accepted_version <= proof.accepted_version:
            raise DomainError("INVALID_STATE")


def _put(state: GameState, survey: SurveyState) -> GameState:
    return state.model_copy(
        update={"puzzles": state.puzzles.model_copy(update={"s03": survey})}
    )


def _check_reference(
    state: GameState, context: EvidenceContext, item: Evidence | None, raw: object
):
    try:
        identifier = _ID.validate_python(raw)
    except ValidationError:
        raise DomainError("INVALID_ARGUMENTS") from None
    if item is None or item.id != identifier:
        raise DomainError("EVIDENCE_STALE")
    return require_current_evidence(
        context,
        state.puzzles,
        identifier,
        item.kind,
        issuer=item.role,
        parents=item.parents,
    )


def _record(
    context: EvidenceContext, model: type[Evidence], survey: SurveyState
) -> dict:
    return dict(
        id=context.id_for(model.kind),
        accepted_version=context.accepted_version,
        survey_rev=survey.survey_rev,
    )


def _mark(
    survey: SurveyState,
    script: ScriptVersion,
    context: EvidenceContext,
    marker_key: str | None,
) -> SurveyState:
    if marker_key == (survey.reference.marker_key if survey.reference else None):
        raise DomainError("NO_STATE_CHANGE")
    marker = _marker(script, marker_key) if marker_key is not None else None
    if marker_key is not None and (marker is None or not marker.anchor_segments):
        raise DomainError("TRACK_REFERENCE_UNSUITABLE")
    if survey.reference:
        survey = survey.change_survey_config()
    if marker is None:
        return survey
    reference = TrackReference(
        **_record(context, TrackReference, survey), marker_key=marker.key
    )
    return survey.model_copy(update={"reference": reference})


def _start(
    state: GameState,
    survey: SurveyState,
    context: EvidenceContext,
    replace_batch_id: str | None,
) -> SurveyState:
    if replace_batch_id is None:
        if survey.batch is not None:
            raise DomainError("EVIDENCE_STALE")
    else:
        _check_reference(state, context, survey.batch, replace_batch_id)
    survey = survey.replace_batch()
    batch = SurveyBatch(
        **_record(context, SurveyBatch, survey),
        reference_id=survey.reference.id if survey.reference else None,
    )
    return survey.model_copy(update={"batch": batch})


def _sample(
    state: GameState,
    script: ScriptVersion,
    survey: SurveyState,
    context: EvidenceContext,
    args: dict,
) -> SurveyState:
    _check_reference(state, context, survey.batch, args["survey_batch_id"])
    aim = args["aim"]
    if args["sample_type"] == "near":
        if aim not in {item.key for item in script.starline_s03.near_aims}:
            raise DomainError("INVALID_ARGUMENTS")
        if survey.near:
            raise DomainError("NO_STATE_CHANGE")
        segments = _near_segments(script, aim)
        if not segments:
            raise DomainError("TRACK_SAMPLE_UNREADABLE")
        sample = NearSample(
            **_record(context, NearSample, survey),
            batch_id=survey.batch.id,
            aim=aim,
            segments=segments,
        )
        return survey.model_copy(update={"near": sample})

    if aim not in {item.key for item in script.starline_s03.far_aims}:
        raise DomainError("INVALID_ARGUMENTS")
    if survey.near is None:
        raise DomainError("TRACK_NEAR_REQUIRED")
    if survey.reference is None:
        raise DomainError("TRACK_REFERENCE_REQUIRED")
    if survey.far:
        raise DomainError("NO_STATE_CHANGE")
    sample = FarSample(
        **_record(context, FarSample, survey),
        batch_id=survey.batch.id,
        reference_id=survey.reference.id,
        aim=aim,
        segments=_far_segments(script, survey.reference, aim),
    )
    return survey.model_copy(update={"far": sample})


def _verify(
    state: GameState,
    script: ScriptVersion,
    survey: SurveyState,
    context: EvidenceContext,
    args: dict,
) -> SurveyState:
    batch, reference, near, far = (
        survey.batch,
        survey.reference,
        survey.near,
        survey.far,
    )
    for item, key in (
        (batch, "survey_batch_id"),
        (reference, "reference_id"),
        (near, "near_sample_id"),
        (far, "far_sample_id"),
    ):
        _check_reference(state, context, item, args[key])
    if survey.verification:
        raise DomainError("NO_STATE_CHANGE")
    shared = set(near.segments) & set(far.segments)
    if not shared:
        raise DomainError("TRACK_NO_OVERLAP")
    if len(shared) != 1:
        raise DomainError("TRACK_OVERLAP_AMBIGUOUS")
    segment = script.starline_s03.break_segment
    if shared != {segment}:
        raise DomainError("TRACK_POSITION_UNCONFIRMED")
    proof = TrackVerification(
        **_record(context, TrackVerification, survey),
        batch_id=batch.id,
        reference_id=reference.id,
        near_id=near.id,
        far_id=far.id,
        segment=segment,
    )
    return survey.model_copy(update={"verification": proof})


def _effects(
    state: GameState,
    script: ScriptVersion,
    role: Role,
    action: ActionDefinition,
    args: dict,
):
    common.require_preconditions(state, action)
    events = []
    for effect in action.effects:
        state, emitted = common.apply_effect(state, script, role, args, effect)
        events.extend(emitted)
    return state, tuple(events)


def apply(
    state: GameState,
    script: ScriptVersion,
    role: Role,
    kind: str,
    args: dict,
    context: EvidenceContext | None,
) -> tuple[GameState, tuple[DomainEvent, ...]]:
    action = common.resolve_action(script, kind, args)
    if role not in action.roles:
        raise DomainError("ROLE_FORBIDDEN")
    survey = state.puzzles.s03
    if survey.installed or (survey.published and kind != "install_rail"):
        raise DomainError("PUZZLE_COMPLETE")
    if state.scene_id != "survey":
        raise DomainError("ACTION_UNAVAILABLE")
    if not common.valid_parameters(action, args):
        raise DomainError("INVALID_ARGUMENTS")
    context = common.require_evidence_context(state, context)
    if kind == "install_rail":
        if survey.published is None:
            raise DomainError("TRACK_NOT_SCANNED")
        if args["segment"] != survey.published.segment:
            raise DomainError("INVALID_ARGUMENTS")
        candidate = _put(
            state,
            survey.model_copy(
                update={
                    "installed": Milestone(accepted_version=context.accepted_version)
                }
            ),
        )
        return _effects(candidate, script, role, action, args)

    if not ready(state, script):
        raise DomainError("TRACK_SURVEY_NOT_READY")
    if kind == "mark_track_reference":
        return _put(state, _mark(survey, script, context, args["marker_key"])), ()
    if kind == "start_track_survey":
        return _put(state, _start(state, survey, context, args["replace_batch_id"])), ()
    if kind == "take_track_sample":
        return _put(state, _sample(state, script, survey, context, args)), ()
    if kind == "verify_track_samples":
        return _put(state, _verify(state, script, survey, context, args)), ()

    _check_reference(state, context, survey.verification, args["verification_id"])
    for item in (survey.batch, survey.reference, survey.near, survey.far):
        _check_reference(state, context, item, item.id)
    publication = TrackPublication(
        accepted_version=context.accepted_version,
        survey_rev=survey.survey_rev,
        segment=survey.verification.segment,
        batch=survey.batch,
        reference=survey.reference,
        near=survey.near,
        far=survey.far,
        verification=survey.verification,
    )
    candidate = _put(
        state,
        SurveyState(
            survey_rev=survey.survey_rev, history=survey.history, published=publication
        ),
    )
    return _effects(candidate, script, role, action, args)
