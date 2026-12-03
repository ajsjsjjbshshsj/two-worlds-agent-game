"""服务端剧本声明：只校验数据，不执行动作，也不读取媒体文件。

校验分两层：
1. 本文件管"单条声明自身合法"——字段类型、取值范围、跨字段一致性；
2. 跨表引用（场景指向、线索归属、媒体可见范围）在 _references.py，
   必须等所有子模型各自合法之后才检查。

校验产物是冻结对象：拒绝常规字段赋值，配合tuple防止无意改写剧本定义。
真正读取这些声明执行规则是 T02/T03 的事。
"""

import re
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    StringConstraints,
    field_validator,
    model_validator,
)

# 双人剧本只有两个角色；用 Literal 让非法角色在解析期就被拒，而不是运行期找不到分支
Role = Literal["a", "b"]  # Role只能取这几个
# public=双方可见；a/b=仅该角色可见。线索、事实、媒体都用它表达可见范围
Audience = Literal["public", "a", "b"]  # 同上
# 会出现在 URL、数据库键和引用里；限定小写字符集免去转义与大小写歧义（数据类型和范围检验）
Identifier = Annotated[StrictStr, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
# 三段式版本号，禁止前导零；存档绑定它，内容一改就必须换版本
Version = Annotated[
    StrictStr,
    StringConstraints(
        pattern=r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$", max_length=32
    ),
]
# 去首尾空格后仍必须有内容（挡住全空白文案），上限 2000 防止异常长文本进投影
Text = Annotated[
    StrictStr, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]
# 事实值/设备值/条件比较值只允许三种原子类型：排除列表、对象和浮点
Scalar = StrictBool | StrictInt | StrictStr
# Strict 系列不接受 True 被当成 1，也不做字符串到数字的静默转换
PositiveInt = Annotated[StrictInt, Field(gt=0)]
# 错误码是给程序分支用的稳定标识，统一大写常量格式
ErrorCode = Annotated[StrictStr, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]{0,63}$")]


class ContentModel(BaseModel):
    # 拒绝拼错/偷偷增加的字段；tuple与冻结模型也避免校验后意外改写定义。
    # validate_default：默认值同样要过校验，避免"默认值本身类型就是错的"。
    model_config = ConfigDict(extra="forbid", frozen=True, validate_default=True)


class RoleDefinition(ContentModel):
    """角色的公开介绍，不定义规则或私密字段；介绍文案仍需作者审核。"""

    id: Role
    name: Text
    description: Text


class ScriptMetadata(ContentModel):
    """唯一可供公开目录使用的模型；不嵌入规则、线索或媒体清单。"""

    id: Identifier
    content_version: Version
    title: Text
    summary: Text
    # 定长两条：只有两个角色，多一条少一条都说明内容写错了
    roles: tuple[RoleDefinition, RoleDefinition]
    difficulty: Literal["easy", "medium", "hard"]
    estimated_minutes: PositiveInt

    @model_validator(mode="after")
    def require_both_roles(self) -> Self:
        # 类型只保证"恰好两条"，这里补上"必须一 a 一 b"，防止两个 b 或重复角色
        if {role.id for role in self.roles} != {"a", "b"}:
            raise ValueError("metadata.roles must contain a and b exactly once")
        return self


class FactCondition(ContentModel):
    """谓词：某事实当前等于某值。"""

    kind: Literal["fact"]
    fact_id: Identifier
    equals: Scalar


class ClueCondition(ContentModel):
    """谓词：某线索是否已被发现。"""

    kind: Literal["clue"]
    clue_id: Identifier
    discovered: StrictBool


class DeviceCondition(ContentModel):
    """谓词：某设备的某个字段等于某值。"""

    kind: Literal["device"]
    device_id: Identifier
    field: Identifier
    equals: Scalar


# 带判别字段的联合类型：JSON 里 kind 决定解析成哪个类。
# 只允许这三种条件声明，不支持任意表达式求值。
Condition = Annotated[
    FactCondition | ClueCondition | DeviceCondition, Field(discriminator="kind")
]


class RoleObservation(ContentModel):
    """某个角色进入该场景时看到的那段文字。"""

    role: Role
    text: Text


class SceneDefinition(ContentModel):
    """一个场景：两条开场观察 + 进出条件 + 场景图出边。"""

    id: Identifier
    title: Text
    # 定长两条：漏掉某个角色，那人进场景就什么都看不到
    observations: tuple[RoleObservation, RoleObservation]
    entry_conditions: tuple[Condition, ...] = ()
    completion_conditions: tuple[Condition, ...] = ()
    next_scene_ids: tuple[Identifier, ...] = ()
    terminal: StrictBool = False

    @model_validator(mode="after")
    def require_both_views(self) -> Self:
        # 集合比较而非顺序比较：a/b 谁在前无所谓，缺一个或重复才是错误
        if {view.role for view in self.observations} != {"a", "b"}:
            raise ValueError("scene.observations must contain a and b exactly once")
        # 重复出边没有额外含义，拒绝它以保持场景图声明清晰。
        if len(set(self.next_scene_ids)) != len(self.next_scene_ids):
            raise ValueError("scene.next_scene_ids contains duplicate references")
        # 终点的定义就是没有下一步，有出边说明内容自相矛盾
        if self.terminal and self.next_scene_ids:
            raise ValueError("terminal scene cannot have next_scene_ids")
        return self


class FactDefinition(ContentModel):
    """世界事实的定义：初始值由内容决定，之后只能由动作效果改变。"""

    id: Identifier
    audience: Audience
    initial_value: Scalar


class ClueDefinition(ContentModel):
    """线索：从属于某个角色，shareable 决定发现后能否用 share_clue 公开文本。"""

    id: Identifier
    role: Role
    text: Text
    shareable: StrictBool
    discovery_conditions: tuple[Condition, ...] = ()


class ParameterDefinition(ContentModel):
    """动作参数的声明：值类型 + 允许取值。自由字符串必须给长度上限。"""

    id: Identifier
    value_type: Literal["boolean", "integer", "string"]
    choices: tuple[Scalar, ...] = ()
    max_length: PositiveInt | None = None
    nullable: Literal[True] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )

    @model_validator(mode="after")
    def check_choices(self) -> Self:
        expected = {"boolean": bool, "integer": int, "string": str}[self.value_type]
        # 用 type(...) is 而不是 isinstance：bool 是 int 的子类，
        # isinstance(True, int) 为真，会把布尔选项混进整数参数
        if any(type(value) is not expected for value in self.choices):
            raise ValueError("choices must match value_type without coercion")
        # 重复选项会让前端出现两个一模一样的按钮
        if len(set(self.choices)) != len(self.choices):
            raise ValueError("choices contains duplicate values")
        if self.max_length is not None and self.value_type != "string":
            raise ValueError("max_length is only valid for strings")
        if self.value_type == "string":
            # 既没有选项也没有长度上限 = 字符串长度不受控
            if not self.choices and self.max_length is None:
                raise ValueError("free string parameter needs max_length")
            if self.max_length is not None and any(
                len(value) > self.max_length for value in self.choices
            ):
                raise ValueError("choices exceeds max_length")
        return self


class DeviceField(ParameterDefinition):
    """装置的一个可调字段；选项至少一个，初始值必须在选项里。"""

    choices: Annotated[tuple[Scalar, ...], Field(min_length=1)]
    initial_value: Scalar
    nullable: None = Field(default=None, exclude=True)

    @model_validator(mode="after")
    def check_initial_value(self) -> Self:
        # 同时比类型和值：0 和 False 的值相等但不是同一回事
        if not any(
            type(self.initial_value) is type(value) and self.initial_value == value
            for value in self.choices
        ):
            raise ValueError("initial_value must be one of choices, with the same type")
        return self


class DeviceDefinition(ContentModel):
    """装置归属于单个角色；谁能操作它由跨表校验（_references）保证。"""

    id: Identifier
    role: Role
    fields: Annotated[tuple[DeviceField, ...], Field(min_length=1)]


class DiscoverClue(ContentModel):
    """效果：让执行者发现一条线索。"""

    op: Literal["discover_clue"]
    clue_id: Identifier


class SetDevice(ContentModel):
    """效果：把动作参数 parameter 的值写到装置字段 field 上。"""

    op: Literal["set_device"]
    device_id: Identifier
    field: Identifier
    parameter: Identifier


class SetFact(ContentModel):
    """效果：把世界事实改成指定值。"""

    op: Literal["set_fact"]
    fact_id: Identifier
    value: Scalar


class EnterScene(ContentModel):
    """效果：切换到另一个场景。"""

    op: Literal["enter_scene"]
    scene_id: Identifier


class RecordVote(ContentModel):
    """效果：把参数 parameter 的值记录为这一票。"""

    op: Literal["record_vote"]
    parameter: Identifier


class Observe(ContentModel):
    """效果：向指定受众追加一段观察文本。"""

    op: Literal["observe"]
    audience: Audience
    text: Text


# 这是允许声明的原语集合，不是执行器注册表；T02才实现对应规则。
# 只接受这六种效果标识，不解释或执行内容中的代码（如eval_python）。
Effect = Annotated[
    DiscoverClue | SetDevice | SetFact | EnterScene | RecordVote | Observe,
    Field(discriminator="op"),
]


SURVEY_EVIDENCE_ACTIONS = frozenset(
    (
        "mark_track_reference",
        "start_track_survey",
        "take_track_sample",
        "verify_track_samples",
    )
)


class ActionDefinition(ContentModel):
    """一个动作：谁、在哪个场景、带什么参数、满足什么前置、产生什么效果。"""

    id: Identifier
    kind: Identifier
    # 至少一个角色、至少一个场景；空列表等于"谁都做不了"或"哪都不能做"
    roles: Annotated[tuple[Role, ...], Field(min_length=1)]
    scene_ids: Annotated[tuple[Identifier, ...], Field(min_length=1)]
    parameters: tuple[ParameterDefinition, ...] = ()
    preconditions: tuple[Condition, ...] = ()
    # Dedicated survey rules create typed evidence outside the generic effects.
    effects: tuple[Effect, ...]
    error_codes: Annotated[tuple[ErrorCode, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def reject_duplicates(self) -> Self:
        if not self.effects and self.kind not in SURVEY_EVIDENCE_ACTIONS:
            raise ValueError("actions require at least one effect")
        # 三个"集合语义"的字段不允许重复：重复角色/场景/错误码没有意义
        for name in ("roles", "scene_ids", "error_codes"):
            values = getattr(self, name)
            if len(set(values)) != len(values):
                raise ValueError(f"actions.{self.id}.{name} contains duplicate values")
        return self


class EndingDefinition(ContentModel):
    """结局：id 是投票选项，scene_id 是结算后展示的场景，summary 是公开回顾文案。"""

    id: Identifier
    scene_id: Identifier
    summary_template: Text


class HintDefinition(ContentModel):
    """NPC 的一条分级提示，绑定到具体场景。"""

    scene_id: Identifier
    # Literal[1,2,3]也会接受True；严格整数防止把布尔值当作提示级别。
    level: Annotated[StrictInt, Field(ge=1, le=3)]
    text: Text


class NpcDefinition(ContentModel):
    """NPC 只有表达职责：公开人设、允许话题、分级提示；没有修改事实的通道。"""

    name: Text
    public_persona: Text
    allowed_topics: Annotated[tuple[Text, ...], Field(min_length=1)]
    hints: tuple[HintDefinition, ...]


class MediaAsset(ContentModel):
    """媒体声明：只校验元数据与路径字符串，不读文件、不检查文件是否存在。"""

    id: Identifier
    kind: Literal["image", "ambience", "sfx", "narration"]
    # 资源也带版本：换文件不换版本会让缓存和存档对不上
    content_version: Version
    audience: Audience
    scene_ids: Annotated[tuple[Identifier, ...], Field(min_length=1)]
    conditions: tuple[Condition, ...] = ()
    path: StrictStr
    alt_text: Text
    # 旁白的文字稿：既作字幕，也是无障碍内容；audience 为 b 时它同样是私密文本
    transcript: Text | None = None
    source: Text
    license: Text

    @field_validator("path")
    @classmethod
    def require_relative_path(cls, value: str) -> str:
        # 只放行相对路径：挡掉绝对路径、盘符、反斜杠、URL 和 .. 穿越
        if not re.fullmatch(r"[A-Za-z0-9_./-]+", value) or any(
            part in {"", ".", ".."} or part.endswith(".") for part in value.split("/")
        ):
            raise ValueError("path must be a canonical relative asset path")
        return value

    @model_validator(mode="after")
    def check_media_kind(self) -> Self:
        # 扩展名必须和 kind 对应：图片配图、音频配声，防止播放器拿到错格式
        suffix = self.path.rsplit(".", 1)[-1].lower()
        supported = (
            {"png", "jpg", "jpeg", "webp"}
            if self.kind == "image"
            else {"mp3", "ogg", "wav", "m4a"}
        )
        if suffix not in supported:
            raise ValueError("path extension does not match media kind")
        # 旁白没有文字稿就无法做字幕和无障碍
        if self.kind == "narration" and self.transcript is None:
            raise ValueError("narration requires transcript")
        return self


class CueDefinition(ContentModel):
    """场景内的一条演出提示：满足 conditions 时播放这些资源。"""

    id: Identifier
    asset_ids: Annotated[tuple[Identifier, ...], Field(min_length=1)]
    conditions: tuple[Condition, ...] = ()
    alt_text: Text


class ScenePresentation(ContentModel):
    """某个场景给某个角色的一份演示配置；每个场景每角色都必须有一条。"""

    scene_id: Identifier
    role: Role
    background_asset_id: Identifier
    cues: tuple[CueDefinition, ...] = ()


class EndingVote(ContentModel):
    """一票：谁投了哪个结局。"""

    role: Role
    ending_id: Identifier


class InitialState(ContentModel):
    """新档开局的初始状态，必须是干净起点。"""

    scene_id: Identifier
    discovered_clues: tuple[Identifier, ...] = ()
    shared_clues: tuple[Identifier, ...] = ()
    votes: tuple[EndingVote, ...] = ()
    completed: StrictBool = False

    @model_validator(mode="after")
    def require_fresh_start(self) -> Self:
        # 开局就带线索/投票/完成标记，等于把别人的进度塞进新档
        if self.discovered_clues or self.shared_clues or self.votes or self.completed:
            raise ValueError(
                "initial_state must start undiscovered, unshared, unvoted and incomplete"
            )
        return self


TideWindow = Literal["early", "middle", "late"]
SweepMode = Literal["quick", "outer", "coastal"]
ChannelReading = Literal["clear", "blocked", "unreadable"]


class TideArchiveDefinition(ContentModel):
    key: Identifier
    label: Text
    text: Text
    windows: Annotated[tuple[TideWindow, ...], Field(min_length=1, max_length=3)]


class TideSweepDefinition(ContentModel):
    mode: SweepMode
    text: Text
    windows: Annotated[tuple[TideWindow, ...], Field(min_length=1, max_length=3)]


class ChannelDefinition(ContentModel):
    window: TideWindow
    sections: tuple[ChannelReading, ChannelReading, ChannelReading]


class LighthouseTideDefinition(ContentModel):
    archives: Annotated[
        tuple[TideArchiveDefinition, ...], Field(min_length=1, max_length=8)
    ]
    sweeps: tuple[TideSweepDefinition, TideSweepDefinition, TideSweepDefinition]
    channels: tuple[ChannelDefinition, ChannelDefinition, ChannelDefinition]

    @model_validator(mode="after")
    def valid_measurement_plan(self) -> Self:
        if (
            len({item.key for item in self.archives}) != len(self.archives)
            or {item.mode for item in self.sweeps} != {"quick", "outer", "coastal"}
            or {item.window for item in self.channels} != {"early", "middle", "late"}
            or any(
                len(set(item.windows)) != len(item.windows)
                for item in (*self.archives, *self.sweeps)
            )
        ):
            raise ValueError("invalid tide measurement definitions")
        continuous = {
            item.window for item in self.channels if item.sections == ("clear",) * 3
        }
        if not any(
            len(common := set(archive.windows) & set(sweep.windows)) == 1
            and common <= continuous
            for archive in self.archives
            for sweep in self.sweeps
        ):
            raise ValueError("tide content needs a reachable continuous route")
        return self


EchoProfileShape = Literal["reflection", "track_peak", "unreadable"]


EchoAmplitude = Annotated[StrictInt, Field(ge=0, le=100)]
EchoSamples = tuple[
    EchoAmplitude,
    EchoAmplitude,
    EchoAmplitude,
    EchoAmplitude,
    EchoAmplitude,
    EchoAmplitude,
    EchoAmplitude,
    EchoAmplitude,
    EchoAmplitude,
]


def classify_echo(samples: EchoSamples) -> EchoProfileShape:
    if max(samples) < 25:
        return "unreadable"
    if samples[4] >= 75 and max(samples[:4] + samples[5:]) <= 35:
        return "track_peak"
    return "reflection"


class EchoBaffleSetting(ContentModel):
    position: Identifier
    label: Text
    shape: EchoProfileShape
    readout: Text
    samples: EchoSamples

    @model_validator(mode="after")
    def check_profile(self) -> Self:
        if self.shape != classify_echo(self.samples):
            raise ValueError("echo samples contradict their profile")
        return self


class StarlineEchoDefinition(ContentModel):
    settings: Annotated[
        tuple[EchoBaffleSetting, ...], Field(min_length=3, max_length=8)
    ]
    maintenance_hint: Text
    unavailable_readout: Text
    completion_text: Text

    @model_validator(mode="after")
    def check_settings(self) -> Self:
        shapes = [setting.shape for setting in self.settings]
        if (
            len({setting.position for setting in self.settings}) != len(self.settings)
            or set(shapes) != {"reflection", "track_peak", "unreadable"}
            or shapes.count("track_peak") != 1
        ):
            raise ValueError(
                "echo settings need distinct positions and one readable track peak"
            )
        return self


TrackSegment = Literal["bridge_1", "bridge_2", "bridge_3"]
NearAim = Literal["near_anchor", "near_glare"]
FarAim = Literal["bridge_anchor", "far_edge"]
TrackSegments = Annotated[tuple[TrackSegment, ...], Field(max_length=3)]


class SurveyMarkerDefinition(ContentModel):
    key: Identifier
    label: Text
    detail: Text
    # A physically usable reference yields an authored far-anchor reading.
    anchor_segments: TrackSegments = ()

    @model_validator(mode="after")
    def check_unique_segments(self) -> Self:
        if len(set(self.anchor_segments)) != len(self.anchor_segments):
            raise ValueError("duplicate marker segment")
        return self


class NearAimDefinition(ContentModel):
    key: NearAim
    label: Text
    segments: TrackSegments


class FarAimDefinition(ContentModel):
    key: FarAim
    label: Text


class StarlineSurveyDefinition(ContentModel):
    maintenance_map: Text
    markers: Annotated[
        tuple[SurveyMarkerDefinition, ...], Field(min_length=2, max_length=8)
    ]
    near_aims: tuple[NearAimDefinition, NearAimDefinition]
    far_aims: tuple[FarAimDefinition, FarAimDefinition]
    far_edge_segments: TrackSegments
    break_segment: Literal["bridge_2"]

    @model_validator(mode="after")
    def check_measurement_paths(self) -> Self:
        near = {option.key: set(option.segments) for option in self.near_aims}
        if (
            len({marker.key for marker in self.markers}) != len(self.markers)
            or near != {"near_anchor": {"bridge_1", "bridge_2"}, "near_glare": set()}
            or any(
                len(set(option.segments)) != len(option.segments)
                for option in self.near_aims
            )
            or {option.key for option in self.far_aims} != {"bridge_anchor", "far_edge"}
            or self.far_edge_segments != ("bridge_3",)
            or not any(not marker.anchor_segments for marker in self.markers)
            or not any(
                set(marker.anchor_segments) == {self.break_segment, "bridge_3"}
                for marker in self.markers
            )
        ):
            raise ValueError(
                "survey content needs distinct choices and a reachable two-sample bridge_2 path"
            )
        return self


STATION_CROSSCHECK_FACT = "station_signal_crosschecked"
STARLINE_APPROACH_ACTIONS = {
    "verify_station_signal",
    "inspect_platform_clearance",
    "lock_platform_alignment",
    "confirm_approach_check",
}


class StarlineApproachDefinition(ContentModel):
    station_record: Text
    platform_edge_mm: PositiveInt
    wheel_flange_mm: PositiveInt
    min_clearance_mm: PositiveInt
    max_clearance_mm: PositiveInt

    @model_validator(mode="after")
    def check_reachable_clearance(self) -> Self:
        if (
            not self.min_clearance_mm
            <= self.platform_edge_mm - self.wheel_flange_mm
            <= self.max_clearance_mm
        ):
            raise ValueError("the aligned platform must have a reachable clearance")
        return self


class ScriptVersion(ContentModel):
    """一个不可变的剧本版本：所有声明在此汇总，引用完整性最后统一校验。"""

    metadata: ScriptMetadata
    puzzle_rules: Literal["p0_v1"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    lighthouse_l03: Literal[True] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    lighthouse_tide: LighthouseTideDefinition | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    starline_s02: StarlineEchoDefinition | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    starline_s03: StarlineSurveyDefinition | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    starline_approach: StarlineApproachDefinition | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    initial_state: InitialState
    scenes: Annotated[tuple[SceneDefinition, ...], Field(min_length=1)]
    facts: tuple[FactDefinition, ...]
    clues: tuple[ClueDefinition, ...]
    devices: tuple[DeviceDefinition, ...]
    actions: Annotated[tuple[ActionDefinition, ...], Field(min_length=1)]
    endings: Annotated[tuple[EndingDefinition, ...], Field(min_length=1)]
    npc: NpcDefinition
    media: Annotated[tuple[MediaAsset, ...], Field(min_length=1)]
    presentation: Annotated[tuple[ScenePresentation, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def check_references(self) -> Self:
        # 结构与跨表引用分开；该函数只在所有子模型已合法后调用。
        from ._references import validate_references

        if self.puzzle_rules is not None and (
            self.metadata.content_version == "1.0.0"
            or self.metadata.id not in {"lighthouse", "starline"}
        ):
            raise ValueError(
                "P0 puzzle rules require a new Lighthouse or Starline version"
            )
        if self.lighthouse_l03 and (
            self.metadata.id != "lighthouse" or self.puzzle_rules != "p0_v1"
        ):
            raise ValueError("L03 requires Lighthouse P0 rules")
        if self.lighthouse_tide and (
            not self.lighthouse_l03
            or not any(
                fact.id == "clock_calibrated"
                and fact.audience == "public"
                and fact.initial_value is False
                for fact in self.facts
            )
        ):
            raise ValueError(
                "Lighthouse tide rules require L03 and the clock calibration fact"
            )
        validate_references(self)
        if self.starline_s02 is not None:
            self.check_starline_echo()
        if self.starline_s03 is not None:
            self.check_starline_survey()
        elif any(action.kind in SURVEY_EVIDENCE_ACTIONS for action in self.actions):
            raise ValueError("survey evidence actions require S03 content")
        if self.starline_approach is not None:
            self.check_starline_approach()
        elif any(action.kind in STARLINE_APPROACH_ACTIONS for action in self.actions):
            raise ValueError("approach evidence actions require S04/S05 content")
        return self

    def check_starline_approach(self) -> None:
        if self.starline_s03 is None or not any(
            fact.id == STATION_CROSSCHECK_FACT
            and fact.audience == "public"
            and fact.initial_value is False
            for fact in self.facts
        ):
            raise ValueError(
                "S04/S05 require the Starline survey and an unchecked station signal"
            )
        reference = ("string", (), 36, None)
        contracts = {
            "verify_station_signal": (
                "a",
                {
                    "shade": ("string", ("glass_panel", "lamp_hood"), None, None),
                    "marks": ("string", ("single_mark", "double_mark"), None, None),
                },
            ),
            "inspect_platform_clearance": ("a", {}),
            "lock_platform_alignment": ("a", {"clearance_id": reference}),
            "confirm_approach_check": ("b", {"lock_id": reference}),
            "dispatch_train": ("b", {"permit_id": reference}),
        }
        for kind, (role, parameters) in contracts.items():
            matches = [action for action in self.actions if action.kind == kind]
            if len(matches) != 1:
                raise ValueError(f"S04/S05 require a unique {kind} action")
            (action,) = matches
            if (
                action.roles != (role,)
                or action.scene_ids != ("boarding",)
                or {
                    param.id: (
                        param.value_type,
                        param.choices,
                        param.max_length,
                        param.nullable,
                    )
                    for param in action.parameters
                }
                != parameters
            ):
                raise ValueError(f"invalid S04/S05 action contract: {kind}")

    def check_starline_echo(self) -> None:
        content = self.starline_s02
        if (
            self.metadata.id != "starline"
            or self.puzzle_rules != "p0_v1"
            or self.initial_state.scene_id != "survey"
            or not any(
                fact.id == "echo_profile_verified"
                and fact.audience == "public"
                and fact.initial_value is False
                for fact in self.facts
            )
        ):
            raise ValueError(
                "S02 requires Starline P0 rules and an unfinished echo fact"
            )
        baffle = next((item for item in self.devices if item.id == "echo_baffle"), None)
        if baffle is None or baffle.role != "a" or len(baffle.fields) != 1:
            raise ValueError("S02 requires a station-owned echo baffle")
        (position,) = baffle.fields
        if (
            position.id != "position"
            or position.value_type != "string"
            or set(position.choices) != {item.position for item in content.settings}
            or any(
                item.position == position.initial_value and item.shape == "track_peak"
                for item in content.settings
            )
        ):
            raise ValueError(
                "echo profiles must cover the baffle settings from an unverified start"
            )

    def check_starline_survey(self) -> None:
        survey = self.starline_s03
        if self.starline_s02 is None:
            raise ValueError("S03 requires S02 echo rules")

        # Match the exact nullable and typed wire contract before content is loaded.
        identifier = ("string", (), 36, None)
        contract = {
            "mark_track_reference": (
                "a",
                {
                    "marker_key": (
                        "string",
                        tuple(m.key for m in survey.markers),
                        None,
                        True,
                    )
                },
            ),
            "start_track_survey": ("b", {"replace_batch_id": ("string", (), 36, True)}),
            "take_track_sample": (
                "b",
                {
                    "survey_batch_id": identifier,
                    "sample_type": ("string", ("near", "far"), None, None),
                    "aim": (
                        "string",
                        tuple(o.key for o in (*survey.near_aims, *survey.far_aims)),
                        None,
                        None,
                    ),
                },
            ),
            "verify_track_samples": (
                "b",
                dict.fromkeys(
                    (
                        "survey_batch_id",
                        "reference_id",
                        "near_sample_id",
                        "far_sample_id",
                    ),
                    identifier,
                ),
            ),
            "scan_track": ("b", {"verification_id": identifier}),
            "install_rail": (
                "a",
                {"segment": ("string", (survey.break_segment,), None, None)},
            ),
        }
        state_effects = {
            "scan_track": (
                SetFact(op="set_fact", fact_id="track_scanned", value=True),
                SetFact(
                    op="set_fact", fact_id="scanned_segment", value=survey.break_segment
                ),
            ),
            "install_rail": (
                SetFact(op="set_fact", fact_id="rail_installed", value=True),
                EnterScene(op="enter_scene", scene_id="boarding"),
            ),
        }
        seen = set()
        for action in self.actions:
            if action.kind not in contract:
                continue
            role, parameters = contract[action.kind]
            actual = {
                p.id: (p.value_type, p.choices, p.max_length, p.nullable)
                for p in action.parameters
            }
            if (
                action.kind in seen
                or action.roles != (role,)
                or action.scene_ids != ("survey",)
                or actual != parameters
                or (
                    action.kind in SURVEY_EVIDENCE_ACTIONS
                    and (action.effects or action.preconditions)
                )
                or tuple(effect for effect in action.effects if effect.op != "observe")
                != state_effects.get(action.kind, ())
            ):
                raise ValueError("invalid S03 action definition")
            seen.add(action.kind)
        if seen != contract.keys():
            raise ValueError("S03 requires all survey actions")
