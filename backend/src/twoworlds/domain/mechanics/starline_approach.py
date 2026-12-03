"""Station optics, platform clearance, and the single-use train acceptance chain."""

from pydantic import TypeAdapter, ValidationError

from twoworlds.content.schema import (
    STARLINE_APPROACH_ACTIONS,
    STATION_CROSSCHECK_FACT,
    ActionDefinition,
    Role,
    ScriptVersion,
)

from ..errors import DomainError
from ..models import GameState, Observation, StateValue
from ..puzzles import (
    ApproachCompletion,
    ApproachPermit,
    ApproachState,
    Clearance,
    Evidence,
    EvidenceContext,
    EvidenceId,
    InvalidatedEvidence,
    PlatformLock,
    require_current_evidence,
)
from . import common, starline

COMMANDS = STARLINE_APPROACH_ACTIONS | {"set_platform", "dispatch_train"}
_STATION_LOG = "a_station_log"
_ID = TypeAdapter(EvidenceId)
_LAMP_PULSES = {"blue_double_flash": 2}
_TRACKS = {
    "unset": "尚未对位",
    "track_1": "一号轨",
    "track_2": "二号轨",
    "track_3": "三号轨",
}


def protects_station_record(script: ScriptVersion, clue_id: str) -> bool:
    return script.starline_approach is not None and clue_id == _STATION_LOG


def crosschecked(state: GameState) -> bool:
    return any(
        item.id == STATION_CROSSCHECK_FACT and item.value is True
        for item in state.facts
    )


def signal_ready(state: GameState) -> bool:
    return (
        state.fact("rail_installed") is True
        and state.fact("signal_confirmed") is True
        and state.fact("confirmed_signal") == "blue_double_flash"
    )


def drive_ready(state: GameState) -> bool:
    engine, sonar, lamp = starline.power_settings(state)
    return (engine, sonar, lamp) == (True, False, True) and starline.power_used(
        engine, sonar, lamp
    ) <= starline.POWER_BUDGET


def _read_gauge(state: GameState, script: ScriptVersion) -> int:
    if state.device("platform", "track") != "track_2":
        raise DomainError("WRONG_TRACK")
    gauge = script.starline_approach
    # The aligned rail exposes the gap between the authored platform and flange edges.
    return gauge.platform_edge_mm - gauge.wheel_flange_mm


def measure_clearance(state: GameState, script: ScriptVersion) -> int:
    gauge = script.starline_approach
    gap = _read_gauge(state, script)
    if not gauge.min_clearance_mm <= gap <= gauge.max_clearance_mm:
        raise DomainError("PLATFORM_CLEARANCE_FAILED")
    return gap


def validate_invariants(state: GameState, *, legacy: bool) -> None:
    approach = state.puzzles.s05
    checked = crosschecked(state)
    if (
        (
            checked
            and not (signal_ready(state) and _STATION_LOG in state.discovered_clues)
        )
        or (
            not legacy
            and state.fact("train_dispatched") is not (approach.dispatched is not None)
        )
        or ((approach.active_evidence() or approach.dispatched) and not checked)
        or (
            approach.active_evidence()
            and (
                state.scene_id != "boarding"
                or state.device("platform", "track") != "track_2"
            )
        )
        or (approach.permit is not None and not drive_ready(state))
        or (
            approach.dispatched
            and (
                (approach.track_rev, approach.drive_power_rev)
                != (approach.dispatched.track_rev, approach.dispatched.drive_power_rev)
                or not any(
                    item.id == approach.dispatched.permit.id
                    and item.reason == "consumed"
                    for item in approach.history
                )
            )
        )
    ):
        raise DomainError("INVALID_STATE")


def authorized_commands(state: GameState, role: Role) -> dict[str, dict[str, str]]:
    """Only current, usable references are offered to the owning command role."""
    if state.scene_id != "boarding" or not signal_ready(state):
        return {}
    if not crosschecked(state):
        return (
            {"verify_station_signal": {}}
            if role == "a" and _STATION_LOG in state.discovered_clues
            else {}
        )
    approach = state.puzzles.s05
    if role == "a":
        commands = {"set_platform": {}}
        if state.device("platform", "track") == "track_2":
            if approach.clearance is None:
                commands["inspect_platform_clearance"] = {}
            elif approach.lock is None:
                commands["lock_platform_alignment"] = {
                    "clearance_id": str(approach.clearance.id)
                }
        return commands
    if approach.lock and drive_ready(state):
        if approach.permit is None:
            return {"confirm_approach_check": {"lock_id": str(approach.lock.id)}}
        return {"dispatch_train": {"permit_id": str(approach.permit.id)}}
    return {}


def observations(
    state: GameState, script: ScriptVersion, role: Role
) -> tuple[Observation, ...]:
    if state.scene_id != "boarding":
        return ()
    approach = state.puzzles.s05
    values = {
        "approach_signal": (
            "站台已完成信号交叉核对。"
            if crosschecked(state)
            else "列车已确认蓝色双闪，等待站台遮光核对。"
            if signal_ready(state)
            else "等待列车端确认真实灯号。"
        ),
        "approach_lock": "机械锁已合。" if approach.lock else "机械锁尚未闭合。",
        "approach_permit": "列车接近许可已就绪。"
        if approach.permit
        else "等待当前接近许可。",
    }
    if role == "a":
        if signal_ready(state) and _STATION_LOG in state.discovered_clues:
            values["approach_optics"] = (
                "遮去站台玻璃反光后，两次真灯闪与两道刻痕对上。"
                if crosschecked(state)
                else script.starline_approach.station_record
            )
        values["approach_track"] = (
            f"本人接车轨道：{_TRACKS[state.device('platform', 'track')]}。"
        )
        if approach.clearance:
            values["approach_gap"] = (
                f"轮缘实测间隙 {measure_clearance(state, script)} 毫米，符合本站通行范围。"
            )
        elif crosschecked(state):
            values["approach_gap"] = "当前没有有效间隙读数。改轨后请重新检查并锁定。"
    else:
        values["approach_power"] = (
            "行驶能源就绪（4/5）。变更后须重新确认许可。"
            if drive_ready(state)
            else "请开启引擎和灯、关闭声呐，再确认接近许可。"
        )
    return tuple(
        Observation(audience=role, topic=topic, text=text)
        for topic, text in values.items()
    )


def _current(
    state: GameState, context: EvidenceContext, item: Evidence | None, raw: str
) -> None:
    try:
        identifier = _ID.validate_python(raw)
    except ValidationError:
        raise DomainError("INVALID_ARGUMENTS") from None
    if item is None or item.id != identifier:
        raise DomainError("EVIDENCE_STALE")
    require_current_evidence(
        context,
        state.puzzles,
        identifier,
        item.kind,
        issuer=item.role,
        parents=item.parents,
    )


def _put(state: GameState, approach: ApproachState) -> GameState:
    return state.model_copy(
        update={"puzzles": state.puzzles.model_copy(update={"s05": approach})}
    )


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


def _dispatch(state: GameState, context: EvidenceContext) -> GameState:
    approach = state.puzzles.s05
    completion = ApproachCompletion(
        accepted_version=context.accepted_version,
        track_rev=approach.track_rev,
        drive_power_rev=approach.drive_power_rev,
        clearance=approach.clearance,
        lock=approach.lock,
        permit=approach.permit,
    )
    permit = approach.permit
    consumed = InvalidatedEvidence(
        id=permit.id,
        kind=permit.kind,
        accepted_version=permit.accepted_version,
        ordinal=permit.ordinal,
        reason="consumed",
    )
    return _put(
        state,
        ApproachState(
            track_rev=approach.track_rev,
            drive_power_rev=approach.drive_power_rev,
            history=tuple(item for item in approach.history if item.kind != permit.kind)
            + (consumed,),
            dispatched=completion,
        ),
    )


def apply(
    state: GameState,
    script: ScriptVersion,
    role: Role,
    kind: str,
    args: dict,
    context: EvidenceContext | None,
):
    action = common.resolve_action(script, kind, args)
    if role not in action.roles:
        raise DomainError("ROLE_FORBIDDEN")
    if kind == "dispatch_train" and state.fact("train_dispatched"):
        raise DomainError("PUZZLE_COMPLETE")
    if state.scene_id != "boarding":
        raise DomainError("ACTION_UNAVAILABLE")
    if not common.valid_parameters(action, args):
        raise DomainError("INVALID_ARGUMENTS")
    if not signal_ready(state):
        raise DomainError("SIGNAL_NOT_CONFIRMED")
    if kind == "verify_station_signal":
        if crosschecked(state):
            raise DomainError("NO_STATE_CHANGE")
        if _STATION_LOG not in state.discovered_clues:
            raise DomainError("CLUE_NOT_DISCOVERED")
        # Masking the shop glass removes its reflection. Masking the lamp removes
        # the only usable signal, so comparing marks then cannot certify the track.
        readable_pulses = (
            _LAMP_PULSES[state.fact("confirmed_signal")]
            if args["shade"] == "glass_panel"
            else 0
        )
        compared_marks = 2 if args["marks"] == "double_mark" else 1
        if readable_pulses != compared_marks:
            raise DomainError("STATION_SIGNAL_MISMATCH")
        if not any(fact.id == STATION_CROSSCHECK_FACT for fact in state.facts):
            state = state.model_copy(
                update={
                    "facts": (
                        *state.facts,
                        StateValue(id=STATION_CROSSCHECK_FACT, value=False),
                    )
                }
            )
        return _effects(state, script, role, action, args)
    if not crosschecked(state):
        raise DomainError("STATION_SIGNAL_NOT_CROSSCHECKED")

    if kind != "set_platform":
        context = common.require_evidence_context(state, context)
        approach = state.puzzles.s05
        if kind == "inspect_platform_clearance":
            measure_clearance(state, script)
            if approach.clearance:
                raise DomainError("NO_STATE_CHANGE")
            evidence = Clearance(
                id=context.id_for(Clearance.kind),
                accepted_version=context.accepted_version,
                track_rev=approach.track_rev,
                track="track_2",
            )
            state = _put(state, approach.model_copy(update={"clearance": evidence}))
            return _effects(state, script, role, action, args)
        if kind == "lock_platform_alignment":
            measure_clearance(state, script)
            _current(state, context, approach.clearance, args["clearance_id"])
            if approach.lock:
                raise DomainError("NO_STATE_CHANGE")
            evidence = PlatformLock(
                id=context.id_for(PlatformLock.kind),
                accepted_version=context.accepted_version,
                track_rev=approach.track_rev,
                clearance_id=approach.clearance.id,
            )
            state = _put(state, approach.model_copy(update={"lock": evidence}))
            return _effects(state, script, role, action, args)
        if kind == "confirm_approach_check":
            _current(state, context, approach.lock, args["lock_id"])
            _current(
                state, context, approach.clearance, str(approach.lock.clearance_id)
            )
            if not drive_ready(state):
                raise DomainError("PRECONDITION_NOT_MET")
            if approach.permit:
                raise DomainError("NO_STATE_CHANGE")
            evidence = ApproachPermit(
                id=context.id_for(ApproachPermit.kind),
                accepted_version=context.accepted_version,
                track_rev=approach.track_rev,
                drive_power_rev=approach.drive_power_rev,
                lock_id=approach.lock.id,
            )
            state = _put(state, approach.model_copy(update={"permit": evidence}))
            return _effects(state, script, role, action, args)

        _current(state, context, approach.permit, args["permit_id"])
        _current(state, context, approach.lock, str(approach.permit.lock_id))
        _current(state, context, approach.clearance, str(approach.lock.clearance_id))
        measure_clearance(state, script)
        if not drive_ready(state):
            raise DomainError("PRECONDITION_NOT_MET")
        state = _dispatch(state, context)

    return _effects(state, script, role, action, args)
