"""Lighthouse calibration and tide commands against an authorized Save snapshot."""

from typing import Literal
from uuid import UUID

from pydantic import TypeAdapter, ValidationError

from twoworlds.content.schema import Role, ScriptVersion, TideWindow

from ..errors import DomainError
from ..models import DomainEvent, GameState
from ..puzzles import (
    ClockCalibration,
    ClockState,
    EvidenceContext,
    EvidenceId,
    EvidenceKind,
    LighthousePuzzles,
    TideCompletion,
    TideRange,
    TideReading,
    TideRescan,
    TideScan,
    TideState,
    TideVerification,
    require_current_evidence,
)
from . import common
from .lighthouse_signal import require_context

TideAction = Literal[
    "stabilize_supply",
    "align_clock_index",
    "inspect_tide_record",
    "submit_tide_range",
    "scan_tide_sweep",
    "verify_tide_sweep",
    "confirm_route",
]
TidePhase = Literal[
    "wait_repair",
    "wait_power",
    "collecting",
    "ready_for_rescan",
    "verified",
    "confirmed",
]

_ROLES: dict[TideAction, Role] = {
    "stabilize_supply": "b",
    "align_clock_index": "a",
    "inspect_tide_record": "a",
    "submit_tide_range": "a",
    "scan_tide_sweep": "b",
    "verify_tide_sweep": "b",
    "confirm_route": "b",
}
_PARAMS = {
    "stabilize_supply": {"mode"},
    "align_clock_index": {"position"},
    "inspect_tide_record": {"record_key"},
    "submit_tide_range": {"reading_id"},
    "scan_tide_sweep": {"mode"},
    "verify_tide_sweep": {"range_id", "scan_id"},
    "confirm_route": {"verification_id"},
}
COMMANDS = frozenset(_ROLES)
_ID = TypeAdapter(EvidenceId)


def state_parts(state: GameState) -> tuple[LighthousePuzzles, ClockState, TideState]:
    puzzles = state.puzzles
    if not isinstance(puzzles, LighthousePuzzles) or puzzles.l04 is None:
        raise DomainError("INVALID_STATE")
    return puzzles, puzzles.l04, puzzles.l05


def powered(state: GameState) -> bool:
    return state.device("power_router", "target") == "tower"


def clock_ready(state: GameState) -> bool:
    _, clock, _ = state_parts(state)
    return powered(state) and clock.mode == "steady" and clock.calibrated is not None


def _put(state: GameState, puzzle: str, value: ClockState | TideState) -> GameState:
    puzzles, _, _ = state_parts(state)
    return state.model_copy(
        update={"puzzles": puzzles.model_copy(update={puzzle: value})}
    )


def _update_tide(state: GameState, tide: TideState, **changes) -> GameState:
    candidate = TideState.model_validate(tide.model_dump() | changes)
    return _put(state, "l05", candidate)


def _archive(script: ScriptVersion, key: object):
    return next(
        (item for item in script.lighthouse_tide.archives if item.key == key), None
    )


def _sweep(script: ScriptVersion, mode: object):
    return next(
        (item for item in script.lighthouse_tide.sweeps if item.mode == mode), None
    )


def _channel(script: ScriptVersion, window: TideWindow):
    return next(
        item.sections
        for item in script.lighthouse_tide.channels
        if item.window == window
    )


def validate_invariants(state: GameState, script: ScriptVersion) -> None:
    _, clock, tide = state_parts(state)
    calibrated = clock.calibrated
    if (
        state.fact("clock_calibrated") is not (calibrated is not None)
        or state.fact("route_confirmed") is not (tide.confirmed is not None)
        or (state.fact("clock_repaired") and calibrated is None)
        or (clock.stabilized_version or 0) > state.version
        or (
            calibrated
            and (
                calibrated.accepted_version > state.version
                or "a_clock_gears" not in state.discovered_clues
            )
        )
        or (tide.records() and not state.fact("clock_repaired"))
        or ((tide.scan or tide.verification) and not powered(state))
        or (tide.verification and clock.mode != "steady")
    ):
        raise DomainError("INVALID_STATE")
    for item in (*tide.records(), *tide.consumed_evidence()):
        if isinstance(item, TideReading):
            source = _archive(script, item.record_key)
            if source is None or source.windows != item.windows:
                raise DomainError("INVALID_STATE")
        elif isinstance(item, TideScan):
            source = _sweep(script, item.mode)
            if source is None or source.windows != item.windows:
                raise DomainError("INVALID_STATE")
        elif isinstance(item, TideRescan) and (
            item.continuous_sections != (True, True, True)
            or _channel(script, item.window) != ("clear",) * 3
        ):
            raise DomainError("INVALID_STATE")


def phase(state: GameState) -> TidePhase:
    _, _, tide = state_parts(state)
    if tide.confirmed:
        return "confirmed"
    if not state.fact("clock_repaired"):
        return "wait_repair"
    if not powered(state):
        return "wait_power"
    if tide.verification:
        return "verified"
    if tide.scan and tide.tide_range:
        return "ready_for_rescan"
    return "collecting"


def available_commands(state: GameState, role: Role) -> tuple[TideAction, ...]:
    _, clock, tide = state_parts(state)
    if state.scene_id != "repair":
        return ()
    current = phase(state)
    power = powered(state)
    if role == "a":
        if current == "wait_repair":
            if (
                power
                and clock.mode == "steady"
                and not clock.calibrated
                and "a_clock_gears" in state.discovered_clues
            ):
                return ("align_clock_index",)
            return ()
        if tide.reading and (
            not tide.submitted_reading or tide.reading.id != tide.submitted_reading.id
        ):
            return "inspect_tide_record", "submit_tide_range"
        return ("inspect_tide_record",)
    if current in {"wait_power", "confirmed"} or not power:
        return ()
    if current == "wait_repair":
        return ("stabilize_supply",)
    if current == "verified":
        return "stabilize_supply", "scan_tide_sweep", "confirm_route"
    if current == "ready_for_rescan":
        return "stabilize_supply", "scan_tide_sweep", "verify_tide_sweep"
    return "stabilize_supply", "scan_tide_sweep"


def _scope(
    state: GameState,
    context: EvidenceContext,
    raw,
    kind: EvidenceKind,
    owner: Role,
    parents: tuple[UUID, ...] | None = None,
):
    try:
        identifier = _ID.validate_python(raw)
    except ValidationError:
        raise DomainError("INVALID_ARGUMENTS") from None
    return require_current_evidence(
        context, state.puzzles, identifier, kind, issuer=owner, parents=parents
    )


def _record(context: EvidenceContext, kind: EvidenceKind):
    return {"id": context.id_for(kind), "accepted_version": context.accepted_version}


def _clock_action(
    state: GameState,
    script: ScriptVersion,
    clock: ClockState,
    kind: str,
    args: dict,
    context: EvidenceContext,
):
    if kind == "stabilize_supply":
        mode = args["mode"]
        if mode not in ("direct", "steady"):
            raise DomainError("INVALID_ARGUMENTS")
        if not powered(state):
            raise DomainError("CLOCK_UNPOWERED")
        if mode == clock.mode:
            raise DomainError("NO_STATE_CHANGE")
        candidate = ClockState(
            mode=mode,
            stabilized_version=context.accepted_version if mode == "steady" else None,
            calibrated=clock.calibrated,
        )
        return _put(state, "l04", candidate), ()

    position = args["position"]
    if position not in ("rest", "scratch"):
        raise DomainError("INVALID_ARGUMENTS")
    if clock.calibrated:
        raise DomainError("NO_STATE_CHANGE")
    if not powered(state):
        raise DomainError("CLOCK_UNPOWERED")
    if "a_clock_gears" not in state.discovered_clues:
        raise DomainError("TOOLS_NOT_READY")
    if clock.stabilized_version is None:
        raise DomainError("CLOCK_SUPPLY_UNSTABLE")
    if position != "rest":
        raise DomainError("CLOCK_ALIGNMENT_WRONG")
    calibration = ClockCalibration(
        accepted_version=context.accepted_version,
        stabilized_version=clock.stabilized_version,
    )
    candidate = _put(state, "l04", clock.model_copy(update={"calibrated": calibration}))
    return common.set_fact(candidate, script, "clock_calibrated", True)


def _read_or_submit(
    state: GameState,
    script: ScriptVersion,
    tide: TideState,
    kind: str,
    args: dict,
    context: EvidenceContext,
) -> GameState:
    if kind == "inspect_tide_record":
        key = args["record_key"]
        if type(key) is not str:
            raise DomainError("INVALID_ARGUMENTS")
        archive = _archive(script, key)
        if archive is None:
            raise DomainError("TIDE_RECORD_UNAVAILABLE")
        if tide.reading and tide.reading.record_key == key:
            raise DomainError("NO_STATE_CHANGE")
        return _update_tide(
            state,
            tide,
            reading=TideReading(
                **_record(context, EvidenceKind.TIDE_READING),
                record_key=archive.key,
                windows=archive.windows,
            ),
        )
    _scope(state, context, args["reading_id"], EvidenceKind.TIDE_READING, "a", ())
    reading = tide.reading
    if tide.submitted_reading == reading:
        raise DomainError("NO_STATE_CHANGE")
    return _update_tide(
        state,
        tide.invalidate_range_dependents(),
        submitted_reading=reading,
        tide_range=TideRange(
            **_record(context, EvidenceKind.TIDE_RANGE), reading_id=reading.id
        ),
    )


def _rescan(
    state: GameState,
    script: ScriptVersion,
    tide: TideState,
    args: dict,
    context: EvidenceContext,
) -> GameState:
    _scope(
        state,
        context,
        args["range_id"],
        EvidenceKind.TIDE_RANGE,
        "a",
        (tide.submitted_reading.id,) if tide.submitted_reading else (),
    )
    _scope(state, context, args["scan_id"], EvidenceKind.TIDE_SCAN, "b", ())
    if tide.verification:
        raise DomainError("NO_STATE_CHANGE")
    windows = set(tide.submitted_reading.windows) & set(tide.scan.windows)
    if not windows:
        raise DomainError("TIDE_NO_OVERLAP")
    if len(windows) != 1:
        raise DomainError("TIDE_OVERLAP_AMBIGUOUS")
    window = next(iter(windows))
    _, clock, _ = state_parts(state)
    # A separate directed measurement checks the entire channel. An unstable
    # load obscures its middle section even if the broad sweep found a window.
    front, middle, end = _channel(script, window)
    sections = (front, middle if clock.mode == "steady" else "unreadable", end)
    if sections != ("clear", "clear", "clear"):
        raise DomainError("TIDE_RESCAN_FAILED")
    basis = {
        "tide_config_rev": tide.tide_config_rev,
        "scan_id": tide.scan.id,
        "range_id": tide.tide_range.id,
    }
    rescan = TideRescan(
        **_record(context, EvidenceKind.TIDE_RESCAN),
        **basis,
        window=window,
        continuous_sections=(True, True, True),
    )
    proof = TideVerification(
        **_record(context, EvidenceKind.TIDE_VERIFICATION),
        **basis,
        rescan_id=rescan.id,
    )
    return _update_tide(state, tide, rescan=rescan, verification=proof)


def _confirm(
    state: GameState,
    script: ScriptVersion,
    tide: TideState,
    args: dict,
    context: EvidenceContext,
):
    _scope(state, context, args["verification_id"], EvidenceKind.TIDE_VERIFICATION, "b")
    reading, tide_range, scan, rescan, verification = (
        tide.submitted_reading,
        tide.tide_range,
        tide.scan,
        tide.rescan,
        tide.verification,
    )
    _scope(state, context, tide_range.id, EvidenceKind.TIDE_RANGE, "a", (reading.id,))
    _scope(state, context, scan.id, EvidenceKind.TIDE_SCAN, "b", ())
    _scope(
        state,
        context,
        rescan.id,
        EvidenceKind.TIDE_RESCAN,
        "b",
        (scan.id, tide_range.id),
    )
    _scope(
        state,
        context,
        verification.id,
        EvidenceKind.TIDE_VERIFICATION,
        "b",
        (scan.id, tide_range.id, rescan.id),
    )
    completed = TideCompletion(
        accepted_version=context.accepted_version,
        tide_config_rev=tide.tide_config_rev,
        submitted_reading=reading,
        tide_range=tide_range,
        scan=scan,
        rescan=rescan,
        verification=verification,
    )
    candidate = _put(
        state,
        "l05",
        TideState(
            tide_config_rev=tide.tide_config_rev,
            history=tide.history,
            confirmed=completed,
        ),
    )
    route = common.resolve_action(script, "confirm_route", {})
    common.require_preconditions(state, route)
    events = []
    for effect in route.effects:
        candidate, emitted = common.apply_effect(candidate, script, "b", {}, effect)
        events.extend(emitted)
    return candidate, tuple(events)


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
    if set(args) != _PARAMS[kind]:
        raise DomainError("INVALID_ARGUMENTS")
    _, clock, tide = state_parts(state)
    if tide.confirmed:
        raise DomainError("PUZZLE_COMPLETE")
    if state.scene_id != "repair" or not state.fact("signal_locked"):
        raise DomainError("PRECONDITION_NOT_MET")
    context = require_context(state, evidence_context)
    if kind in {"stabilize_supply", "align_clock_index"}:
        return _clock_action(state, script, clock, kind, args, context)

    if not state.fact("clock_repaired"):
        raise DomainError("CLOCK_NOT_REPAIRED")
    if kind in {"inspect_tide_record", "submit_tide_range"}:
        return _read_or_submit(state, script, tide, kind, args, context), ()

    # Check opaque references even after a power cut. Invalidated IDs have one
    # rejection shape and cannot disclose whether another Save owns them.
    if kind in {"verify_tide_sweep", "confirm_route"} and not powered(state):
        if kind == "verify_tide_sweep":
            _scope(state, context, args["range_id"], EvidenceKind.TIDE_RANGE, "a")
            _scope(state, context, args["scan_id"], EvidenceKind.TIDE_SCAN, "b")
        else:
            _scope(
                state,
                context,
                args["verification_id"],
                EvidenceKind.TIDE_VERIFICATION,
                "b",
            )
    if not powered(state):
        raise DomainError("CLOCK_UNPOWERED")
    if kind == "scan_tide_sweep":
        definition = _sweep(script, args["mode"])
        if definition is None:
            raise DomainError("INVALID_ARGUMENTS")
        if tide.scan and tide.scan.mode == definition.mode:
            raise DomainError("NO_STATE_CHANGE")
        scan = TideScan(
            **_record(context, EvidenceKind.TIDE_SCAN),
            tide_config_rev=tide.tide_config_rev,
            mode=definition.mode,
            windows=definition.windows,
        )
        return _update_tide(state, tide.replace_scan(), scan=scan), ()
    if kind == "verify_tide_sweep":
        return _rescan(state, script, tide, args, context), ()
    return _confirm(state, script, tide, args, context)
