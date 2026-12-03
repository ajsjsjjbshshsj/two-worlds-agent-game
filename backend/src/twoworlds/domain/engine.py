"""纯函数命令边界；不访问文件、网络、数据库、时钟或AI。"""

from pydantic import TypeAdapter, ValidationError

from twoworlds.content.schema import STATION_CROSSCHECK_FACT, Identifier, ScriptVersion

from .errors import DomainError
from .mechanics import (
    common,
    lighthouse,
    lighthouse_signal,
    lighthouse_tide,
    starline,
    starline_approach,
    starline_echo,
    starline_survey,
)
from .models import CommandResult, DeviceState, DomainEvent, GameState, StateValue
from .puzzle_configuration import update_puzzle_configuration
from .puzzles import (
    ClockState,
    EchoProfileState,
    EvidenceContext,
    LighthousePuzzles,
    StarlinePuzzles,
)

_CLUE_ID = TypeAdapter(Identifier)
# Only these explicitly imported modules can execute rules. Content cannot name
# a Python module, callable or expression to load dynamically.
_MECHANICS = {"lighthouse": lighthouse, "starline": starline}


def _require_script(script: ScriptVersion) -> ScriptVersion:
    if not isinstance(script, ScriptVersion):
        raise DomainError("INVALID_SCRIPT")
    try:
        # 从普通数据重建嵌套模型，防止继续使用绕过校验的字段或可变容器。
        validated = ScriptVersion.model_validate(
            script.model_dump(mode="python", warnings=False)
        )
    except (ValidationError, TypeError, KeyError, AttributeError):
        raise DomainError("INVALID_SCRIPT") from None
    if validated.metadata.id not in _MECHANICS:
        raise DomainError("SCRIPT_UNSUPPORTED")
    if any(
        action.kind == "share_clue" or action.id == "share_clue"
        for action in validated.actions
    ):
        raise DomainError("INVALID_SCRIPT")
    return validated


def create_initial_state(script: ScriptVersion) -> GameState:
    script = _require_script(script)
    puzzles = None
    if script.puzzle_rules == "p0_v1":
        puzzles = (
            LighthousePuzzles(l04=ClockState() if script.lighthouse_tide else None)
            if script.metadata.id == "lighthouse"
            else StarlinePuzzles(
                s02=EchoProfileState() if script.starline_s02 else None
            )
        )
    state = GameState(
        script_id=script.metadata.id,
        script_version=script.metadata.content_version,
        version=0,
        scene_id=script.initial_state.scene_id,
        facts=tuple(
            StateValue(id=item.id, value=item.initial_value) for item in script.facts
        ),
        devices=tuple(
            DeviceState(
                id=item.id,
                fields=tuple(
                    StateValue(id=field.id, value=field.initial_value)
                    for field in item.fields
                ),
            )
            for item in script.devices
        ),
        discovered_clues=script.initial_state.discovered_clues,
        shared_clues=script.initial_state.shared_clues,
        votes=script.initial_state.votes,
        completed=script.initial_state.completed,
        puzzles=puzzles,
    )
    try:
        state = state.model_copy(
            update={
                "observations": _MECHANICS[script.metadata.id].observations(
                    state, script
                )
            }
        )
        _validate_state(state, script)
    except (StopIteration, KeyError, ValidationError, TypeError):
        raise DomainError("INVALID_SCRIPT") from None
    return state


def _unique(items) -> dict:
    indexed = {item.id: item for item in items}
    if len(indexed) != len(items):
        raise DomainError("INVALID_STATE")
    return indexed


def _validate_state(state: GameState, script: ScriptVersion) -> None:
    if (state.puzzles is not None) != (script.puzzle_rules == "p0_v1"):
        raise DomainError("INVALID_STATE")
    facts, definitions = _unique(state.facts), _unique(script.facts)
    # R1 development saves omit the S04 fact. Keep that omission on read and
    # retain their actual end state. A live boarding save still has to verify.
    legacy_approach = (
        script.starline_approach is not None
        and STATION_CROSSCHECK_FACT not in facts
        and facts.keys() == definitions.keys() - {STATION_CROSSCHECK_FACT}
    )
    if (facts.keys() != definitions.keys() and not legacy_approach) or any(
        type(item.value) is not type(definitions[item.id].initial_value)
        for item in state.facts
    ):
        raise DomainError("INVALID_STATE")
    devices, device_definitions = _unique(state.devices), _unique(script.devices)
    if devices.keys() != device_definitions.keys():
        raise DomainError("INVALID_STATE")
    for device in state.devices:
        fields = _unique(device.fields)
        options = _unique(device_definitions[device.id].fields)
        if fields.keys() != options.keys() or any(
            not any(
                common.same(item.value, choice) for choice in options[item.id].choices
            )
            for item in device.fields
        ):
            raise DomainError("INVALID_STATE")
    clues = _unique(script.clues)
    if (
        len(set(state.discovered_clues)) != len(state.discovered_clues)
        or not set(state.discovered_clues) <= clues.keys()
        or len(set(state.shared_clues)) != len(state.shared_clues)
        or not set(state.shared_clues) <= set(state.discovered_clues)
        or any(not clues[key].shareable for key in state.shared_clues)
    ):
        raise DomainError("INVALID_STATE")
    endings = _unique(script.endings)
    votes = {item.role: item.ending_id for item in state.votes}
    agreed = len(votes) == 2 and votes["a"] == votes["b"]
    scene = next(item for item in script.scenes if item.id == state.scene_id)
    if (
        len(votes) != len(state.votes)
        or not set(votes.values()) <= endings.keys()
        or state.fact("completed") is not state.completed
        or state.completed is not agreed
        or scene.terminal is not state.completed
    ):
        raise DomainError("INVALID_STATE")
    if state.completed:
        if (
            state.ending_id != votes["a"]
            or state.fact("ending_id") != state.ending_id
            or endings[state.ending_id].scene_id != state.scene_id
        ):
            raise DomainError("INVALID_STATE")
    elif state.ending_id is not None or not common.same(
        state.fact("ending_id"), definitions["ending_id"].initial_value
    ):
        raise DomainError("INVALID_STATE")
    if not common.conditions_met(state, scene.entry_conditions):
        raise DomainError("INVALID_STATE")
    mechanics = _MECHANICS[script.metadata.id]
    mechanics.validate_invariants(state, script)
    if script.lighthouse_l03:
        lighthouse_signal.validate_invariants(state)
    if script.lighthouse_tide:
        lighthouse_tide.validate_invariants(state, script)
    if script.starline_s02:
        starline_echo.validate_invariants(state, script)
    if script.starline_s03:
        starline_survey.validate_invariants(state, script)
    if script.starline_approach:
        starline_approach.validate_invariants(state, legacy=legacy_approach)
    if state.observations != mechanics.observations(state, script):
        raise DomainError("INVALID_STATE")


def validate_state(state: GameState, script: ScriptVersion) -> GameState:
    """校验剧本及其对应状态，返回重新构造的冻结状态。"""
    state, _ = validate_state_and_script(state, script)
    return state


def validate_state_and_script(
    state: GameState, script: ScriptVersion
) -> tuple[GameState, ScriptVersion]:
    """一次校验并返回命令和投影实际使用的状态、剧本。"""
    script = _require_script(script)
    if not isinstance(state, GameState):
        raise DomainError("INVALID_STATE")
    try:
        # 即使调用方用了model_copy/construct绕过字段校验，这里也不接受坏快照。
        state = GameState.model_validate(
            state.model_dump(mode="python", warnings=False)
        )
        if (state.script_id, state.script_version) != (
            script.metadata.id,
            script.metadata.content_version,
        ):
            raise DomainError("SCRIPT_MISMATCH")
        _validate_state(state, script)
    except (ValidationError, StopIteration, KeyError, TypeError):
        raise DomainError("INVALID_STATE") from None
    return state, script


def apply_command(
    state: GameState,
    script: ScriptVersion,
    actor_role: str,
    action: dict,
    *,
    evidence_context: EvidenceContext | None = None,
) -> CommandResult:
    state, script = validate_state_and_script(state, script)
    if type(actor_role) is not str or actor_role not in {"a", "b"}:
        raise DomainError("ROLE_FORBIDDEN")
    if (
        type(action) is not dict
        or set(action) != {"kind", "args"}
        or type(action["kind"]) is not str
        or type(action["args"]) is not dict
    ):
        raise DomainError("INVALID_COMMAND")
    if state.completed:
        raise DomainError("SAVE_COMPLETED")
    if action["kind"] == "share_clue":
        return _share_clue(state, script, actor_role, action["args"])
    try:
        if script.lighthouse_l03 and action["kind"] in lighthouse_signal.COMMANDS:
            candidate, events = lighthouse_signal.apply(
                state,
                script,
                actor_role,
                action["kind"],
                action["args"],
                evidence_context,
            )
        elif script.lighthouse_tide and action["kind"] in lighthouse_tide.COMMANDS:
            candidate, events = lighthouse_tide.apply(
                state,
                script,
                actor_role,
                action["kind"],
                action["args"],
                evidence_context,
            )
        elif script.starline_s02 and action["kind"] in starline_echo.COMMANDS:
            candidate, events = starline_echo.apply(
                state,
                script,
                actor_role,
                action["kind"],
                action["args"],
                evidence_context,
            )
        elif script.starline_s03 and action["kind"] in starline_survey.COMMANDS:
            candidate, events = starline_survey.apply(
                state,
                script,
                actor_role,
                action["kind"],
                action["args"],
                evidence_context,
            )
        elif script.starline_approach and action["kind"] in starline_approach.COMMANDS:
            candidate, events = starline_approach.apply(
                state,
                script,
                actor_role,
                action["kind"],
                action["args"],
                evidence_context,
            )
        elif script.starline_s02 and action["kind"] in starline_echo.S03_ACTIONS:
            raise DomainError("ACTION_UNAVAILABLE")
        else:
            candidate, events = _apply_supported_command(
                state, script, actor_role, action
            )
        return _finish_command(
            state, script, candidate, events, action["kind"], evidence_context
        )
    except (StopIteration, KeyError, ValidationError, TypeError):
        # Schema合法不代表新机关值已经有处理器；仍按领域错误拒绝，原状态未改。
        raise DomainError("INVALID_SCRIPT") from None


def shareable_clue_ids(
    state: GameState, script: ScriptVersion, role: str
) -> tuple[str, ...]:
    if state.completed:
        return ()
    return tuple(
        sorted(
            clue.id
            for clue in script.clues
            if clue.role == role
            and clue.shareable
            and not starline_approach.protects_station_record(script, clue.id)
            and clue.id in state.discovered_clues
            and clue.id not in state.shared_clues
        )
    )


def _share_clue(
    state: GameState, script: ScriptVersion, role: str, args: dict
) -> CommandResult:
    if set(args) != {"clue_id"} or type(args["clue_id"]) is not str:
        raise DomainError("INVALID_ARGUMENTS")
    try:
        clue_id = _CLUE_ID.validate_python(args["clue_id"])
    except ValidationError:
        raise DomainError("INVALID_ARGUMENTS") from None
    clue = next(
        (clue for clue in script.clues if clue.id == clue_id and clue.role == role),
        None,
    )
    if clue is None or clue.id not in state.discovered_clues:
        raise DomainError("CLUE_NOT_DISCOVERED")
    if not clue.shareable or starline_approach.protects_station_record(script, clue_id):
        raise DomainError("CLUE_NOT_SHAREABLE")
    if clue_id in state.shared_clues:
        raise DomainError("NO_STATE_CHANGE")
    version = state.version + 1
    candidate = state.model_copy(
        update={
            "shared_clues": tuple(sorted((*state.shared_clues, clue_id))),
            "version": version,
        }
    )
    return CommandResult(
        candidate,
        (
            DomainEvent(
                kind="clue_shared",
                audience="public",
                subject_id=clue_id,
                text=clue.text,
                version=version,
            ),
        ),
    )


def _apply_supported_command(
    state: GameState, script: ScriptVersion, actor_role: str, action: dict
) -> tuple[GameState, tuple[DomainEvent, ...]]:
    definition = common.resolve_action(script, action["kind"], action["args"])
    if actor_role not in definition.roles:
        raise DomainError("ROLE_FORBIDDEN")
    if state.scene_id not in definition.scene_ids:
        raise DomainError("ACTION_UNAVAILABLE")
    if not common.valid_parameters(definition, action["args"]):
        if definition.kind == "repair_clock" and action["args"] == {"mode": "fast"}:
            raise DomainError("REPAIR_MODE_UNSAFE")
        raise DomainError("INVALID_ARGUMENTS")
    common.require_preconditions(state, definition)
    if (
        script.lighthouse_tide
        and definition.kind == "repair_clock"
        and not lighthouse_tide.clock_ready(state)
    ):
        raise DomainError("CLOCK_NOT_CALIBRATED")
    if script.metadata.id == "starline":
        starline.check_action(state, definition, action["args"])
    candidate, events = state, []
    for effect in definition.effects:
        candidate, emitted = common.apply_effect(
            candidate, script, actor_role, action["args"], effect
        )
        events.extend(emitted)
    if definition.kind == "vote_ending":
        candidate, emitted = common.settle_votes(candidate, script)
        events.extend(emitted)
    return candidate, tuple(events)


def _finish_command(
    state: GameState,
    script: ScriptVersion,
    candidate: GameState,
    emitted: tuple[DomainEvent, ...],
    kind: str,
    context: EvidenceContext | None,
) -> CommandResult:
    if candidate == state:
        # Observe文案不算游戏状态变化，不让重复设置仅凭生成事件消耗版本。
        raise DomainError("NO_STATE_CHANGE")
    events = list(emitted)
    observations = _MECHANICS[script.metadata.id].observations(candidate, script)
    for item in observations:
        if item not in state.observations:
            events.append(
                DomainEvent(
                    kind="observation_changed",
                    audience=item.audience,
                    subject_id=item.topic,
                    text=item.text,
                )
            )
    candidate = candidate.model_copy(
        update={
            "observations": observations,
            "version": state.version + 1,
            "puzzles": update_puzzle_configuration(state, candidate),
        }
    )
    if script.lighthouse_l03 and kind == "set_emitter":
        candidate = lighthouse_signal.record_emitter_change(state, candidate, context)
    _validate_state(candidate, script)
    return CommandResult(
        candidate,
        tuple(
            event.model_copy(update={"version": candidate.version}) for event in events
        ),
    )
