"""从完整世界逐字段构造个人展示值；不输出内部规则、文件路径或伙伴秘密。"""

from collections.abc import Sequence
from typing import Annotated, Literal

from pydantic import Field, StrictBool, StrictInt, field_serializer, field_validator

from twoworlds.content.schema import (
    ContentModel,
    EchoProfileShape,
    EchoSamples,
    Identifier,
    PositiveInt,
    Role,
    Scalar,
    ScriptVersion,
    Text,
    Version,
)

from .audio import operation_sounds
from .engine import shareable_clue_ids, validate_state_and_script
from .errors import DomainError
from .mechanics import (
    lighthouse_signal,
    lighthouse_tide,
    starline_approach,
    starline_echo,
    starline_survey,
)
from .mechanics.common import conditions_met
from .models import GameState
from .persistence import DialogueTurn, Question, UTCDateTime
from .puzzles import (
    Beat,
    Bridge,
    Challenge,
    EvidenceId,
    EvidenceKind,
    FarSample,
    LighthousePuzzles,
    NearSample,
    Reply,
    TideRange,
    TideReading,
    TideScan,
    TideState,
    TideWindow,
)
from .visuals import VisualEffect, project_visuals
from .recap import (
    PUBLIC_PROGRESS_FACTS,
    PublicEvent,
    PublicHistory,
    PublicRecap,
    public_display_events,
    read_public_history,
)


class ClueView(ContentModel):
    id: Identifier
    text: Text


class DeviceFieldView(ContentModel):
    id: Identifier
    value: Scalar


class DeviceView(ContentModel):
    id: Identifier
    fields: tuple[DeviceFieldView, ...]


class ObservationView(ContentModel):
    topic: Identifier
    text: Text


class PuzzleMilestoneView(ContentModel):
    kind: Literal[
        "signal_locked",
        "clock_calibrated",
        "route_confirmed",
        "echo_profile_verified",
        "track_published",
        "rail_installed",
        "train_dispatched",
    ]
    accepted_version: PositiveInt


class PuzzleEvidenceView(ContentModel):
    id: EvidenceId
    kind: EvidenceKind
    beats: tuple[Beat, Beat] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    windows: tuple[TideWindow, ...] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    reading_id: EvidenceId | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    segments: tuple[Bridge, ...] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class PuzzleEvidenceHistoryView(ContentModel):
    id: EvidenceId
    kind: EvidenceKind
    accepted_version: PositiveInt
    reason: Literal["configuration_changed", "replaced", "consumed"]


class PublicView(ContentModel):
    clues: tuple[ClueView, ...]
    ending: Identifier | None
    events: tuple[PublicEvent, ...] = ()
    recap: PublicRecap = PublicRecap()
    puzzle_milestones: tuple[PuzzleMilestoneView, ...] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class DialogueView(ContentModel):
    """本人私聊轮次；角色过滤在投影内完成，伙伴看不到提问原文。"""

    question: Question
    answer: Text
    mode: Literal["demo", "provider", "fallback"]
    created_at: UTCDateTime


class NpcHintView(ContentModel):
    level: int
    text: Text


class NpcView(ContentModel):
    name: Text
    can_talk: bool
    hints: tuple[NpcHintView, ...]


class LighthouseSignalView(ContentModel):
    phase: lighthouse_signal.SignalPhase
    contrast_confirmed: StrictBool
    contrast_marked: StrictBool
    commands: tuple[lighthouse_signal.SignalAction, ...]
    challenge_id: EvidenceId | None = None
    beats: tuple[Beat, Beat] | None = None
    own_reply: tuple[Beat, Beat] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    private_hint: str | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class TideRecordView(ContentModel):
    key: Identifier
    label: str


class LighthouseTideView(ContentModel):
    phase: lighthouse_tide.TidePhase
    commands: tuple[lighthouse_tide.TideAction, ...]
    powered: StrictBool
    calibrated: StrictBool
    status: str
    records: tuple[TideRecordView, ...] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    reading_id: EvidenceId | None = None
    reading: str | None = Field(default=None, exclude_if=lambda value: value is None)
    submitted: str | None = Field(default=None, exclude_if=lambda value: value is None)
    range_id: EvidenceId | None = None
    scan_id: EvidenceId | None = None
    scan: str | None = Field(default=None, exclude_if=lambda value: value is None)
    verification_id: EvidenceId | None = None
    stale: StrictBool


class BaffleOptionView(ContentModel):
    position: Identifier
    label: Text


class StationEchoView(ContentModel):
    role: Literal["a"] = "a"
    verified: StrictBool
    commands: tuple[Literal["set_echo_baffle"], ...]
    position: Identifier
    options: tuple[BaffleOptionView, ...]
    maintenance_hint: Text | None


class TrainEchoView(ContentModel):
    role: Literal["b"] = "b"
    verified: StrictBool
    commands: tuple[Literal["capture_echo_profile"], ...]
    shape: EchoProfileShape
    readout: Text
    samples: EchoSamples | None


class SurveyOptionView(ContentModel):
    key: Identifier
    label: Text


class StationMarkerView(SurveyOptionView):
    detail: Text


class SurveySampleView(ContentModel):
    id: EvidenceId
    aim: Identifier
    segments: tuple[Bridge, ...]


class SurveyProgressView(ContentModel):
    phase: starline_survey.SurveyPhase
    ready: StrictBool
    commands: tuple[starline_survey.SurveyAction, ...]
    reference_set: StrictBool
    near_done: StrictBool
    far_done: StrictBool
    segment: Bridge | None


class StationSurveyView(SurveyProgressView):
    role: Literal["a"] = "a"
    maintenance_map: Text | None
    markers: tuple[StationMarkerView, ...]
    selected_marker: Identifier | None


class TrainSurveyView(SurveyProgressView):
    role: Literal["b"] = "b"
    batch_id: EvidenceId | None
    reference_id: EvidenceId | None
    near: SurveySampleView | None
    far: SurveySampleView | None
    verification_id: EvidenceId | None
    near_options: tuple[SurveyOptionView, ...]
    far_options: tuple[SurveyOptionView, ...]


class PersonalView(ContentModel):
    clues: tuple[ClueView, ...]
    dialogue: tuple[DialogueView, ...] = ()
    npc_view: NpcView | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    devices: tuple[DeviceView, ...]
    observations: tuple[ObservationView, ...]
    puzzle_evidence: tuple[PuzzleEvidenceView, ...] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    lighthouse_signal: LighthouseSignalView | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    lighthouse_tide: LighthouseTideView | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    starline_echo: StationEchoView | TrainEchoView | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    starline_survey: StationSurveyView | TrainSurveyView | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    puzzle_evidence_history: tuple[PuzzleEvidenceHistoryView, ...] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )

    @field_serializer("devices")
    def device_object(
        self, devices: tuple[DeviceView, ...]
    ) -> dict[str, dict[str, Scalar]]:
        # 内部保持嵌套冻结；每次序列化才新建既定JSON装置对象，不共享字典。
        return {
            item.id: {field.id: field.value for field in item.fields}
            for item in devices
        }

    @field_validator("devices", mode="before")
    @classmethod
    def read_device_object(cls, value):
        if type(value) is dict:
            if any(
                type(identifier) is not str
                or type(fields) is not dict
                or any(type(field) is not str for field in fields)
                for identifier, fields in value.items()
            ):
                raise ValueError("devices must map string IDs to field objects")
            return tuple(
                {
                    "id": identifier,
                    "fields": tuple(
                        {"id": field, "value": current}
                        for field, current in sorted(fields.items())
                    ),
                }
                for identifier, fields in sorted(value.items())
            )
        return value


class ParameterView(ContentModel):
    nullable: Literal[True] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    id: Identifier
    value_type: Literal["boolean", "integer", "string"]
    choices: tuple[Scalar, ...]
    max_length: PositiveInt | None


class ActionView(ContentModel):
    id: Identifier
    kind: Identifier
    parameters: tuple[ParameterView, ...]


class MediaReference(ContentModel):
    asset_id: Identifier
    kind: Literal["image", "ambience", "sfx", "narration"]
    alt_text: Text
    transcript: Text | None


class CueView(ContentModel):
    id: Identifier
    alt_text: Text
    assets: tuple[MediaReference, ...]


class PresentationView(ContentModel):
    operation_sfx: tuple[Identifier, ...] = ()
    background: MediaReference | None
    cues: tuple[CueView, ...]
    visual_state: tuple[VisualEffect, ...] = ()


class PlayerSnapshot(ContentModel):
    """独立的个人快照，不继承或嵌入GameState/ScriptVersion。"""

    script_id: Identifier
    script_version: Version
    version: Annotated[StrictInt, Field(ge=0)]
    role: Role
    scene_id: Identifier
    completed: StrictBool
    public: PublicView
    personal: PersonalView
    available_actions: tuple[ActionView, ...]
    presentation: PresentationView


def _actions(
    state: GameState, script: ScriptVersion, role: Role
) -> tuple[ActionView, ...]:
    if state.completed:
        return ()
    approach = (
        starline_approach.authorized_commands(state, role)
        if script.starline_approach
        else {}
    )
    actions = [
        ActionView(
            id=action.id,
            kind=action.kind,
            parameters=tuple(
                ParameterView(
                    id=parameter.id,
                    value_type=parameter.value_type,
                    choices=(approach[action.kind][parameter.id],)
                    if parameter.id in approach.get(action.kind, {})
                    else parameter.choices,
                    max_length=parameter.max_length,
                    nullable=parameter.nullable,
                )
                for parameter in sorted(action.parameters, key=lambda item: item.id)
            ),
        )
        for action in sorted(script.actions, key=lambda item: item.id)
        if role in action.roles
        and not (script.lighthouse_l03 and action.kind in lighthouse_signal.COMMANDS)
        and not (script.lighthouse_tide and action.kind == "confirm_route")
        and not (script.starline_s02 and action.kind in starline_survey.COMMANDS)
        and (
            not script.starline_approach
            or action.kind not in starline_approach.COMMANDS
            or action.kind in approach
        )
        and not (
            script.lighthouse_tide
            and action.kind == "repair_clock"
            and not lighthouse_tide.clock_ready(state)
        )
        and state.scene_id in action.scene_ids
        and conditions_met(state, action.preconditions)
    ]
    choices = shareable_clue_ids(state, script, role)
    if choices:
        actions.append(
            ActionView(
                id="share_clue",
                kind="share_clue",
                parameters=(
                    ParameterView(
                        id="clue_id",
                        value_type="string",
                        choices=choices,
                        max_length=64,
                    ),
                ),
            )
        )
    actions.append(
        ActionView(
            id="talk",
            kind="talk",
            parameters=(
                ParameterView(
                    id="question", value_type="string", choices=(), max_length=1000
                ),
            ),
        )
    )
    return tuple(sorted(actions, key=lambda action: action.id))


def _presentation(
    state: GameState, script: ScriptVersion, role: Role
) -> PresentationView:
    view = next(
        item
        for item in script.presentation
        if item.scene_id == state.scene_id and item.role == role
    )
    assets = {item.id: item for item in script.media}

    def reference(identifier: str) -> MediaReference | None:
        asset = assets[identifier]
        if (
            asset.audience not in {"public", role}
            or state.scene_id not in asset.scene_ids
            or not conditions_met(state, asset.conditions)
        ):
            return None
        return MediaReference(
            asset_id=asset.id,
            kind=asset.kind,
            alt_text=asset.alt_text,
            transcript=asset.transcript,
        )

    cues = []
    for cue in sorted(view.cues, key=lambda item: item.id):
        if not conditions_met(state, cue.conditions):
            continue
        allowed = tuple(
            media
            for identifier in cue.asset_ids
            if (media := reference(identifier)) is not None
        )
        # 不返回空演出的ID/文字；它也可能透露尚未开放的内容。
        if allowed:
            cues.append(CueView(id=cue.id, alt_text=cue.alt_text, assets=allowed))
    return PresentationView(
        background=reference(view.background_asset_id),
        cues=tuple(cues),
        visual_state=project_visuals(state, script.metadata.id, role),
        operation_sfx=tuple(
            sorted(
                {
                    asset.asset_id
                    for cue in cues
                    for asset in cue.assets
                    if asset.kind == "sfx"
                    and asset.asset_id in operation_sounds(script.metadata.id)
                }
            )
        ),
    )


def _lighthouse_signal(
    state: GameState, script: ScriptVersion, role: Role
) -> LighthouseSignalView | None:
    if not script.lighthouse_l03 or not isinstance(state.puzzles, LighthousePuzzles):
        return None
    echo = state.puzzles.l03
    return LighthouseSignalView(
        phase=lighthouse_signal.phase(echo),
        contrast_confirmed=echo.beam_contrast_confirmed is not None,
        contrast_marked=echo.beam_marked_version is not None,
        commands=lighthouse_signal.available_commands(state, role),
        challenge_id=echo.challenge.id if echo.challenge else None,
        beats=echo.challenge.beats if echo.challenge else None,
        own_reply=echo.reply.beats if role == "a" and echo.reply else None,
        private_hint="维护带：将本轮两拍按相反顺序发回。"
        if role == "a" and "a_maintenance_log" in state.discovered_clues
        else None,
    )


def _lighthouse_tide(
    state: GameState, script: ScriptVersion, role: Role
) -> LighthouseTideView | None:
    content = script.lighthouse_tide
    if not content or not state.fact("signal_locked"):
        return None
    _, clock, tide = lighthouse_tide.state_parts(state)
    power = lighthouse_tide.powered(state)
    stable = power and clock.mode == "steady"
    reading = tide.reading if role == "a" else None
    submitted = tide.submitted_reading if role == "a" else None
    scan = tide.scan if role == "b" else None
    archives = {item.key: item for item in content.archives}
    sweeps = {item.mode: item for item in content.sweeps}
    windows = {"early": "早段", "middle": "中段", "late": "晚段"}

    if role == "a":
        status = (
            "时钟断电。"
            if not power
            else "齿轮仍在抖动，等搭档稳住供电。"
            if not stable
            else "齿轮运转平稳。擦痕不是基准，复位看静止刻线。"
            if "a_clock_gears" in state.discovered_clues
            else "齿轮运转平稳。可以检查时钟齿轮。"
        )
    else:
        target = "灯塔" if power else "岸侧"
        load = (
            "稳流，读数平稳"
            if stable
            else "直送，负载有波动"
            if power
            else "灯塔无负载"
        )
        status = f"能源路由到{target}。负载仪表显示{load}。"

    return LighthouseTideView(
        phase=lighthouse_tide.phase(state),
        commands=lighthouse_tide.available_commands(state, role),
        powered=power,
        calibrated=clock.calibrated is not None,
        status=status,
        records=tuple(
            TideRecordView(key=item.key, label=item.label) for item in content.archives
        )
        if role == "a" and state.fact("clock_repaired") and not tide.confirmed
        else None,
        reading_id=reading.id if reading else None,
        reading=archives[reading.record_key].text if reading else None,
        submitted="、".join(windows[window] for window in submitted.windows)
        if submitted
        else None,
        range_id=tide.tide_range.id if tide.tide_range else None,
        scan_id=scan.id if scan else None,
        scan=sweeps[scan.mode].text if scan else None,
        verification_id=tide.verification.id
        if role == "b" and tide.verification
        else None,
        stale=any(item.role == role for item in tide.history)
        and not tide.verification
        and not tide.confirmed,
    )


def _starline_echo(
    state: GameState, script: ScriptVersion, role: Role
) -> StationEchoView | TrainEchoView | None:
    content = script.starline_s02
    if content is None:
        return None
    verified = starline_echo.current(state).verified is not None
    commands = starline_echo.available_commands(state, role)
    if role == "a":
        return StationEchoView(
            verified=verified,
            commands=tuple(cmd for cmd in commands if cmd == "set_echo_baffle"),
            position=starline_echo.baffle_position(state),
            options=tuple(
                BaffleOptionView(position=setting.position, label=setting.label)
                for setting in content.settings
            )
            if commands
            else (),
            maintenance_hint=content.maintenance_hint
            if "a_station_log" in state.discovered_clues
            else None,
        )
    observation = starline_echo.readout(state, script)
    return TrainEchoView(
        verified=verified,
        commands=tuple(cmd for cmd in commands if cmd == "capture_echo_profile"),
        shape=observation.shape if observation else "unreadable",
        readout=observation.readout if observation else content.unavailable_readout,
        samples=observation.samples if observation else None,
    )


def _starline_survey(
    state: GameState, script: ScriptVersion, role: Role
) -> StationSurveyView | TrainSurveyView | None:
    content = script.starline_s03
    if content is None:
        return None
    survey = state.puzzles.s03
    commands = starline_survey.available_commands(state, script, role)
    progress = dict(
        phase=starline_survey.phase(survey),
        ready=starline_survey.ready(state, script),
        commands=commands,
        reference_set=survey.reference is not None,
        near_done=survey.near is not None,
        far_done=survey.far is not None,
        segment=survey.published.segment if survey.published else None,
    )
    if role == "a":
        revealed = "a_station_log" in state.discovered_clues
        return StationSurveyView(
            **progress,
            maintenance_map=content.maintenance_map if revealed else None,
            markers=tuple(
                StationMarkerView(
                    key=marker.key, label=marker.label, detail=marker.detail
                )
                for marker in content.markers
            )
            if revealed
            else (),
            selected_marker=survey.reference.marker_key if survey.reference else None,
        )
    near, far = survey.near, survey.far
    can_sample = "take_track_sample" in commands
    return TrainSurveyView(
        **progress,
        batch_id=survey.batch.id if survey.batch else None,
        reference_id=survey.reference.id if survey.reference else None,
        near=SurveySampleView(id=near.id, aim=near.aim, segments=near.segments)
        if near
        else None,
        far=SurveySampleView(id=far.id, aim=far.aim, segments=far.segments)
        if far
        else None,
        verification_id=survey.verification.id if survey.verification else None,
        near_options=tuple(
            SurveyOptionView(key=item.key, label=item.label)
            for item in content.near_aims
        )
        if can_sample and near is None
        else (),
        far_options=tuple(
            SurveyOptionView(key=item.key, label=item.label)
            for item in content.far_aims
        )
        if can_sample and near and survey.reference
        else (),
    )


def _puzzle_evidence(
    state: GameState, role: Role
) -> tuple[PuzzleEvidenceView, ...] | None:
    if state.puzzles is None:
        return None
    result = []
    for chapter in state.puzzles.chapters():
        for item in chapter.records():
            if isinstance(item, TideRange) and isinstance(chapter, TideState):
                # B can refer to the active submission without reading A's source.
                reading = chapter.submitted_reading if role == "a" else None
                result.append(
                    PuzzleEvidenceView(
                        id=item.id,
                        kind=item.kind,
                        reading_id=reading.id if reading else None,
                        windows=reading.windows if reading else None,
                    )
                )
            elif item.role == role:
                result.append(
                    PuzzleEvidenceView(
                        id=item.id,
                        kind=item.kind,
                        beats=item.beats
                        if isinstance(item, (Challenge, Reply))
                        else None,
                        windows=item.windows
                        if isinstance(item, (TideReading, TideScan))
                        else None,
                        segments=item.segments
                        if isinstance(item, (NearSample, FarSample))
                        else None,
                    )
                )
    return tuple(result)


def _puzzle_evidence_history(
    state: GameState, role: Role
) -> tuple[PuzzleEvidenceHistoryView, ...] | None:
    if state.puzzles is None:
        return None
    return tuple(
        PuzzleEvidenceHistoryView(
            id=item.id,
            kind=item.kind,
            accepted_version=item.accepted_version,
            reason=item.reason,
        )
        for chapter in state.puzzles.chapters()
        for item in chapter.history
        if item.role == role
    )


def _puzzle_milestones(state: GameState) -> tuple[PuzzleMilestoneView, ...] | None:
    puzzles = state.puzzles
    if puzzles is None:
        return None
    if isinstance(puzzles, LighthousePuzzles):
        values = (
            ("signal_locked", puzzles.l03.locked),
            ("clock_calibrated", puzzles.l04.calibrated if puzzles.l04 else None),
            ("route_confirmed", puzzles.l05.confirmed),
        )
    else:
        values = (
            ("echo_profile_verified", puzzles.s02.verified if puzzles.s02 else None),
            ("track_published", puzzles.s03.published),
            ("rail_installed", puzzles.s03.installed),
            ("train_dispatched", puzzles.s05.dispatched),
        )
    return tuple(
        PuzzleMilestoneView(kind=kind, accepted_version=item.accepted_version)
        for kind, item in values
        if item is not None
    )


def project_save(
    state: GameState,
    script: ScriptVersion,
    role: str,
    public_history: PublicHistory | None = None,
    dialogues: Sequence[DialogueTurn] = (),
) -> PlayerSnapshot:
    """role须由可信调用方提供；本函数只做内容权限投影，不执行身份认证。"""
    state, script = validate_state_and_script(state, script)
    if type(role) is not str or role not in {"a", "b"}:
        raise DomainError("ROLE_FORBIDDEN")
    events, recap = (), PublicRecap()
    if public_history is not None:
        history, recap = read_public_history(public_history, script, state.ending_id)
        scenes = [
            step.subject_id for step in recap.milestones if step.kind == "scene_entered"
        ]
        shared = {
            step.subject_id for step in recap.milestones if step.kind == "clue_shared"
        }
        facts = {
            step.kind for step in recap.milestones if step.kind in PUBLIC_PROGRESS_FACTS
        }
        expected_facts = {
            fact.id
            for fact in script.facts
            if fact.audience == "public"
            and fact.id in PUBLIC_PROGRESS_FACTS
            and state.fact(fact.id) is True
            and fact.initial_value is not True
        }
        if (
            history.through_version != state.version
            or (scenes[-1] if scenes else script.initial_state.scene_id)
            != state.scene_id
            or shared != set(state.shared_clues)
            or facts != expected_facts
        ):
            raise DomainError("INVALID_PUBLIC_HISTORY")
        # Older internal saves could share this record. Validate the unchanged
        # stored history above, then omit its old disclosure from the new view.
        recap = recap.model_copy(
            update={
                "milestones": tuple(
                    step
                    for step in recap.milestones
                    if step.kind != "clue_shared"
                    or not starline_approach.protects_station_record(
                        script, step.subject_id
                    )
                )
            }
        )
        events = public_display_events(recap)
    scene = next(item for item in script.scenes if item.id == state.scene_id)
    clues = sorted(script.clues, key=lambda item: item.id)
    devices = {item.id: item for item in state.devices}
    observations = tuple(
        item
        for item in sorted(state.observations, key=lambda item: item.topic)
        if item.audience == role
        and (
            not script.starline_approach
            or item.topic not in {"dispatch_ready", "platform", "confirmed_signal"}
        )
    )
    if script.starline_approach:
        observations += starline_approach.observations(state, script, role)
    return PlayerSnapshot(
        script_id=state.script_id,
        script_version=state.script_version,
        version=state.version,
        role=role,
        scene_id=state.scene_id,
        completed=state.completed,
        public=PublicView(
            clues=tuple(
                ClueView(id=clue.id, text=clue.text)
                for clue in clues
                if clue.id in state.shared_clues
                and not starline_approach.protects_station_record(script, clue.id)
            ),
            ending=state.ending_id if state.completed else None,
            events=events,
            recap=recap,
            puzzle_milestones=_puzzle_milestones(state),
        ),
        personal=PersonalView(
            npc_view=NpcView(
                name=script.npc.name,
                can_talk=not state.completed,
                hints=tuple(
                    NpcHintView(level=hint.level, text=hint.text)
                    for hint in sorted(script.npc.hints, key=lambda item: item.level)
                    if hint.scene_id == state.scene_id
                ),
            ),
            lighthouse_signal=_lighthouse_signal(state, script, role),
            lighthouse_tide=_lighthouse_tide(state, script, role),
            starline_echo=_starline_echo(state, script, role),
            starline_survey=_starline_survey(state, script, role),
            puzzle_evidence=_puzzle_evidence(state, role),
            puzzle_evidence_history=_puzzle_evidence_history(state, role),
            clues=tuple(
                ClueView(id=clue.id, text=clue.text)
                for clue in clues
                if clue.role == role and clue.id in state.discovered_clues
            ),
            dialogue=tuple(
                DialogueView(**turn.model_dump(exclude={"role"}))
                for turn in dialogues
                if turn.role == role
            ),
            devices=tuple(
                DeviceView(
                    id=definition.id,
                    fields=tuple(
                        DeviceFieldView(
                            id=field.id,
                            value=next(
                                item.value
                                for item in devices[definition.id].fields
                                if item.id == field.id
                            ),
                        )
                        for field in sorted(definition.fields, key=lambda item: item.id)
                    ),
                )
                for definition in sorted(script.devices, key=lambda item: item.id)
                if definition.role == role
            ),
            observations=(
                ObservationView(
                    topic="scene",
                    text=next(
                        item.text for item in scene.observations if item.role == role
                    ),
                ),
            )
            + tuple(
                ObservationView(topic=item.topic, text=item.text)
                for item in observations
            ),
        ),
        available_actions=_actions(state, script, role),
        presentation=_presentation(state, script, role),
    )
