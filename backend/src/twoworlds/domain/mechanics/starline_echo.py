"""S02 baffle and echo capture for a versioned Starline survey."""

from typing import Literal

from twoworlds.content.schema import EchoBaffleSetting, Role, ScriptVersion, SetDevice

from ..errors import DomainError
from ..models import DomainEvent, GameState
from ..puzzles import (
    EchoProfileEvidence,
    EchoProfileMilestone,
    EchoProfileState,
    EvidenceContext,
    StarlinePuzzles,
)
from . import common, starline

EchoAction = Literal["set_echo_baffle", "capture_echo_profile"]
COMMANDS = frozenset(("set_echo_baffle", "capture_echo_profile"))
S03_ACTIONS = frozenset(("scan_track", "install_rail"))
_SET_BAFFLE = SetDevice(
    op="set_device", device_id="echo_baffle", field="position", parameter="position"
)


def current(state: GameState) -> EchoProfileState:
    if not isinstance(state.puzzles, StarlinePuzzles) or state.puzzles.s02 is None:
        raise DomainError("INVALID_STATE")
    return state.puzzles.s02


def baffle_position(state: GameState) -> str:
    return state.device("echo_baffle", "position")


def station_ready(state: GameState) -> bool:
    return (
        "a_station_log" in state.discovered_clues
        and state.device("echo_gate", "position") == "east"
    )


def readout(state: GameState, script: ScriptVersion) -> EchoBaffleSetting | None:
    engine, sonar, lamp = starline.power_settings(state)
    if (
        not station_ready(state)
        or "b_power_board" not in state.discovered_clues
        or engine
        or not sonar
        or starline.power_used(engine, sonar, lamp) > starline.POWER_BUDGET
    ):
        return None
    return next(
        item
        for item in script.starline_s02.settings
        if item.position == baffle_position(state)
    )


def available_commands(state: GameState, role: Role) -> tuple[EchoAction, ...]:
    if state.scene_id != "survey":
        return ()
    if role == "a" and station_ready(state):
        return ("set_echo_baffle",)
    if (
        role == "b"
        and "b_power_board" in state.discovered_clues
        and current(state).verified is None
    ):
        return ("capture_echo_profile",)
    return ()


def validate_invariants(state: GameState, script: ScriptVersion) -> None:
    proof = current(state).verified
    if state.fact("echo_profile_verified") is not (proof is not None) or (
        script.starline_s03 is None
        and (state.scene_id != "survey" or state.fact("track_scanned"))
    ):
        raise DomainError("INVALID_STATE")
    if not proof:
        return
    sample = proof.sample
    if (
        sample.script_version != state.script_version
        or not {"a_station_log", "b_power_board"} <= set(state.discovered_clues)
        or not 0
        <= state.puzzles.s03.survey_rev - sample.survey_rev
        <= state.version - proof.accepted_version
        or not any(
            item.position == sample.baffle
            and item.shape == sample.shape
            and item.samples == sample.samples
            for item in script.starline_s02.settings
        )
    ):
        raise DomainError("INVALID_STATE")


def apply(
    state: GameState,
    script: ScriptVersion,
    role: Role,
    kind: EchoAction,
    args: dict,
    context: EvidenceContext | None,
) -> tuple[GameState, tuple[DomainEvent, ...]]:
    owner = "a" if kind == "set_echo_baffle" else "b"
    if role != owner:
        raise DomainError("ROLE_FORBIDDEN")
    if state.scene_id != "survey":
        raise DomainError("ACTION_UNAVAILABLE")
    if kind == "set_echo_baffle":
        if set(args) != {"position"} or not any(
            item.position == args["position"] for item in script.starline_s02.settings
        ):
            raise DomainError("INVALID_ARGUMENTS")
        if "a_station_log" not in state.discovered_clues:
            raise DomainError("CLUE_NOT_DISCOVERED")
        if not station_ready(state):
            raise DomainError("ECHO_BAFFLE_UNAVAILABLE")
        return common.apply_effect(state, script, role, args, _SET_BAFFLE)

    if args:
        raise DomainError("INVALID_ARGUMENTS")
    if "b_power_board" not in state.discovered_clues:
        raise DomainError("CLUE_NOT_DISCOVERED")
    if current(state).verified is not None:
        raise DomainError("ECHO_PROFILE_ALREADY_VERIFIED")
    observation = readout(state, script)
    if observation is None or observation.shape == "unreadable":
        raise DomainError("ECHO_PROFILE_UNREADABLE")
    if observation.shape == "reflection":
        raise DomainError("ECHO_PROFILE_REFLECTION")

    context = common.require_evidence_context(state, context)
    engine, sonar, lamp = starline.power_settings(state)
    sample = EchoProfileEvidence(
        id=context.id_for(EchoProfileEvidence.kind),
        accepted_version=context.accepted_version,
        script_version=state.script_version,
        survey_rev=state.puzzles.s03.survey_rev,
        echo_gate=state.device("echo_gate", "position"),
        baffle=observation.position,
        sonar=sonar,
        engine=engine,
        lamp=lamp,
        shape=observation.shape,
        samples=observation.samples,
    )
    verified = EchoProfileMilestone(
        accepted_version=context.accepted_version, sample=sample
    )
    candidate = state.model_copy(
        update={
            "puzzles": state.puzzles.model_copy(
                update={"s02": EchoProfileState(verified=verified)}
            )
        }
    )
    return common.set_fact(candidate, script, "echo_profile_verified", True)
