"""Lighthouse 1.1 signal commands, executed against one trusted save snapshot."""

from typing import Literal
from uuid import UUID

from pydantic import TypeAdapter, ValidationError

from twoworlds.content.schema import Role, ScriptVersion

from ..errors import DomainError
from ..models import DomainEvent, GameState
from ..puzzles import (
    Beat,
    BeamChange,
    BeamContrast,
    BeamObservation,
    Challenge,
    EchoCompletion,
    EchoState,
    EchoVerification,
    EvidenceContext,
    EvidenceId,
    EvidenceKind,
    LighthousePuzzles,
    Reply,
    require_current_evidence,
)
from . import common
from .lighthouse import beam_is_clear

SignalAction = Literal[
    "mark_beam_change",
    "confirm_beam_contrast",
    "send_echo_request",
    "return_echo_reply",
    "verify_echo_reply",
    "lock_signal",
]
SignalPhase = Literal["idle", "invalidated", "open", "responded", "verified", "locked"]

_ROLES: dict[SignalAction, Role] = {
    "mark_beam_change": "a",
    "confirm_beam_contrast": "b",
    "send_echo_request": "b",
    "return_echo_reply": "a",
    "verify_echo_reply": "b",
    "lock_signal": "b",
}
COMMANDS = frozenset(_ROLES)
_ID = TypeAdapter(EvidenceId)
_BEATS = TypeAdapter(tuple[Beat, Beat])
_PATTERNS: tuple[tuple[Beat, Beat], ...] = (("short", "long"), ("long", "short"))


def _echo(state: GameState) -> EchoState:
    if not isinstance(state.puzzles, LighthousePuzzles):
        raise DomainError("INVALID_STATE")
    return state.puzzles.l03


def _put_echo(state: GameState, **changes) -> GameState:
    echo = EchoState.model_validate(_echo(state).model_dump() | changes)
    return state.model_copy(
        update={"puzzles": state.puzzles.model_copy(update={"l03": echo})}
    )


def _both_read(state: GameState) -> bool:
    return {"a_maintenance_log", "b_sea_chart"} <= set(state.discovered_clues)


def _aligned(state: GameState) -> bool:
    return (
        _both_read(state)
        and state.device("emitter", "angle") == 90
        and state.device("emitter", "pattern") == "pulse"
        and state.device("filter", "filter") == "amber"
    )


def require_context(
    state: GameState, evidence_context: EvidenceContext | None
) -> EvidenceContext:
    if evidence_context is None or (
        evidence_context.script_id,
        evidence_context.script_version,
        evidence_context.accepted_version,
    ) != (state.script_id, state.script_version, state.version + 1):
        raise DomainError("INVALID_STATE")
    return evidence_context


def record_emitter_change(
    before: GameState, after: GameState, context: EvidenceContext | None
) -> GameState:
    """Record the single-variable contrast using the same beam model as B's observation."""
    echo = _echo(after)
    if (
        echo.beam_contrast_confirmed is not None
        or not _both_read(before)
        or before.device("emitter", "angle") != after.device("emitter", "angle")
        or beam_is_clear(before) == beam_is_clear(after)
    ):
        return after
    context = require_context(before, context)
    change = BeamChange(
        id=context.id_for(EvidenceKind.BEAM_CHANGE),
        accepted_version=context.accepted_version,
        optics_rev=echo.optics_rev,
        angle=after.device("emitter", "angle"),
        before_pattern=before.device("emitter", "pattern"),
        after_pattern=after.device("emitter", "pattern"),
    )
    return _put_echo(after, beam_change=change)


def validate_invariants(state: GameState) -> None:
    echo = _echo(state)
    if (
        state.fact("signal_locked") is not (echo.locked is not None)
        or echo.rounds_issued > state.version
        or (echo.beam_marked_version or 0) > state.version
    ):
        raise DomainError("INVALID_STATE")
    if echo.beam_change and (
        state.scene_id != "calibration"
        or not _both_read(state)
        or state.device("filter", "filter") != "amber"
        or echo.beam_change.angle != state.device("emitter", "angle")
        or echo.beam_change.after_pattern != state.device("emitter", "pattern")
    ):
        raise DomainError("INVALID_STATE")
    challenge = echo.locked.challenge if echo.locked else echo.challenge
    if challenge and (
        not echo.rounds_issued
        or echo.beam_contrast_confirmed is None
        or echo.beam_contrast_confirmed.accepted_version >= challenge.accepted_version
        or challenge.beats != _PATTERNS[(echo.rounds_issued - 1) % len(_PATTERNS)]
    ):
        raise DomainError("INVALID_STATE")
    if echo.challenge and (state.scene_id != "calibration" or not _aligned(state)):
        raise DomainError("INVALID_STATE")


def phase(echo: EchoState) -> SignalPhase:
    if echo.locked:
        return "locked"
    if echo.verification:
        return "verified"
    if echo.reply:
        return "responded"
    if echo.challenge:
        return "open"
    return "invalidated" if echo.rounds_issued else "idle"


def available_commands(state: GameState, role: Role) -> tuple[SignalAction, ...]:
    echo = _echo(state)
    if state.scene_id != "calibration":
        return ()
    if echo.beam_contrast_confirmed is None:
        if not echo.beam_change:
            return ()
        if role == "a" and echo.beam_marked_version is None:
            return ("mark_beam_change",)
        if role == "b" and echo.beam_marked_version is not None:
            return ("confirm_beam_contrast",)
        return ()
    if not _aligned(state):
        return ()
    if role == "a":
        return ("return_echo_reply",) if echo.challenge and not echo.reply else ()
    if echo.verification:
        return "send_echo_request", "lock_signal"
    if echo.reply:
        return "send_echo_request", "verify_echo_reply"
    return ("send_echo_request",)


def _require_reference(
    state: GameState,
    context: EvidenceContext,
    identifier: UUID,
    kind: EvidenceKind,
    issuer: Role,
    parents: tuple[UUID, ...] = (),
) -> None:
    require_current_evidence(
        context, state.puzzles, identifier, kind, issuer=issuer, parents=parents
    )


def _observe_contrast(state: GameState, context: EvidenceContext) -> GameState:
    echo = _echo(state)
    if echo.beam_change is None or echo.beam_marked_version is None:
        raise DomainError("PRECONDITION_NOT_MET")
    change = echo.beam_change
    _require_reference(state, context, change.id, EvidenceKind.BEAM_CHANGE, "a")
    observed = beam_is_clear(state)
    # The recorded transition kept the angle and filter constant. Evaluate its
    # previous light using the same observation rule instead of a client reading.
    before_clear = beam_is_clear(state, pattern=change.before_pattern)
    if observed == before_clear:
        raise DomainError("PRECONDITION_NOT_MET")
    milestone = BeamContrast(
        accepted_version=context.accepted_version,
        change=change,
        marked_version=echo.beam_marked_version,
        observation=BeamObservation(
            id=context.id_for(EvidenceKind.BEAM_OBSERVATION),
            accepted_version=context.accepted_version,
            optics_rev=echo.optics_rev,
            change_id=change.id,
            before_clear=before_clear,
            after_clear=observed,
        ),
    )
    return _put_echo(
        state,
        beam_change=None,
        beam_marked_version=None,
        beam_contrast_confirmed=milestone,
    )


def _arguments(kind: str, args: dict) -> tuple[UUID | None, tuple[Beat, Beat] | None]:
    if kind in {"mark_beam_change", "confirm_beam_contrast"}:
        if args:
            raise DomainError("INVALID_ARGUMENTS")
        return None, None
    key = "replace_challenge_id" if kind == "send_echo_request" else "challenge_id"
    expected = {key, "beats"} if kind == "return_echo_reply" else {key}
    if set(args) != expected:
        raise DomainError("INVALID_ARGUMENTS")
    try:
        identifier = (
            None
            if kind == "send_echo_request" and args[key] is None
            else _ID.validate_python(args[key])
        )
        if kind == "return_echo_reply":
            if type(args["beats"]) not in {list, tuple}:
                raise DomainError("INVALID_ARGUMENTS")
            return identifier, _BEATS.validate_python(args["beats"])
    except ValidationError:
        raise DomainError("INVALID_ARGUMENTS") from None
    return identifier, None


def apply(
    state: GameState,
    script: ScriptVersion,
    role: Role,
    kind: str,
    args: dict,
    evidence_context: EvidenceContext | None,
) -> tuple[GameState, tuple[DomainEvent, ...]]:
    if role != _ROLES[kind]:
        raise DomainError("ROLE_FORBIDDEN")
    identifier, beats = _arguments(kind, args)
    echo = _echo(state)
    if echo.locked:
        raise DomainError("PUZZLE_COMPLETE")
    if state.scene_id != "calibration":
        raise DomainError("PRECONDITION_NOT_MET")
    context = require_context(state, evidence_context)
    if kind in {"mark_beam_change", "confirm_beam_contrast"}:
        if echo.beam_contrast_confirmed or (
            kind == "mark_beam_change" and echo.beam_marked_version
        ):
            raise DomainError("NO_STATE_CHANGE")
        if kind == "confirm_beam_contrast":
            return _observe_contrast(state, context), ()
        if echo.beam_change is None:
            raise DomainError("PRECONDITION_NOT_MET")
        return _put_echo(state, beam_marked_version=context.accepted_version), ()

    challenge = echo.challenge
    if identifier is not None:
        _require_reference(state, context, identifier, EvidenceKind.CHALLENGE, "b")
    elif challenge is not None:
        raise DomainError("EVIDENCE_STALE")
    if echo.beam_contrast_confirmed is None or not _aligned(state):
        raise DomainError("PRECONDITION_NOT_MET")
    if kind == "send_echo_request":
        if challenge:
            state = state.model_copy(
                update={
                    "puzzles": state.puzzles.model_copy(
                        update={"l03": echo.replace_challenge()}
                    )
                }
            )
        return _put_echo(
            state,
            rounds_issued=echo.rounds_issued + 1,
            challenge=Challenge(
                id=context.id_for(EvidenceKind.CHALLENGE),
                accepted_version=context.accepted_version,
                optics_rev=echo.optics_rev,
                beats=_PATTERNS[echo.rounds_issued % len(_PATTERNS)],
            ),
        ), ()

    if challenge is None:
        raise DomainError("EVIDENCE_STALE")
    reply = echo.reply
    if kind == "return_echo_reply":
        if reply is not None:
            raise DomainError("ECHO_STAGE_MISMATCH")
        if beats != challenge.beats[::-1]:
            raise DomainError("ECHO_REPLY_WRONG")
        assert beats is not None
        return _put_echo(
            state,
            reply=Reply(
                id=context.id_for(EvidenceKind.REPLY),
                accepted_version=context.accepted_version,
                optics_rev=echo.optics_rev,
                challenge_id=challenge.id,
                beats=beats,
            ),
        ), ()
    if reply is None:
        raise DomainError("ECHO_STAGE_MISMATCH")
    _require_reference(
        state, context, reply.id, EvidenceKind.REPLY, "a", (challenge.id,)
    )
    if kind == "verify_echo_reply":
        if echo.verification is not None:
            raise DomainError("ECHO_STAGE_MISMATCH")
        return _put_echo(
            state,
            verification=EchoVerification(
                id=context.id_for(EvidenceKind.ECHO_VERIFICATION),
                accepted_version=context.accepted_version,
                optics_rev=echo.optics_rev,
                challenge_id=challenge.id,
                reply_id=reply.id,
            ),
        ), ()
    verification = echo.verification
    if verification is None:
        raise DomainError("ECHO_STAGE_MISMATCH")
    _require_reference(
        state,
        context,
        verification.id,
        EvidenceKind.ECHO_VERIFICATION,
        "b",
        (challenge.id, reply.id),
    )
    completed = EchoCompletion(
        accepted_version=context.accepted_version,
        optics_rev=echo.optics_rev,
        challenge=challenge,
        reply=reply,
        verification=verification,
    )
    candidate = _put_echo(
        state, challenge=None, reply=None, verification=None, locked=completed
    )
    lock = common.resolve_action(script, "lock_signal", {})
    common.require_preconditions(state, lock)
    events = []
    for effect in lock.effects:
        candidate, emitted = common.apply_effect(candidate, script, role, {}, effect)
        events.extend(emitted)
    return candidate, tuple(events)
