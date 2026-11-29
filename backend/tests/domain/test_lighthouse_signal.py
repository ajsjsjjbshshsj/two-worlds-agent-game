from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest

from twoworlds.content import loader
from twoworlds.domain.engine import apply_command, create_initial_state
from twoworlds.domain.errors import DomainError
from twoworlds.domain.projection import project_save
from twoworlds.domain.puzzles import EvidenceContext, EvidenceKind


@pytest.fixture
def signal_script():
    return loader.ScriptLoader(Path(loader.__file__).parent / "scripts").load(
        "lighthouse", "1.1.0"
    )


SETUP = (
    ("a", "inspect", {"target": "maintenance_log"}),
    ("b", "inspect", {"target": "sea_chart"}),
    ("b", "set_filter", {"filter": "amber"}),
    ("a", "set_emitter", {"angle": 90, "pattern": "steady"}),
    ("a", "set_emitter", {"angle": 90, "pattern": "pulse"}),
    ("a", "mark_beam_change", {}),
    ("b", "confirm_beam_contrast", {}),
)


def run(state, script, role, kind, **args):
    context = EvidenceContext(
        save_id="save_signal",
        script_id=state.script_id,
        script_version=state.script_version,
        accepted_version=state.version + 1,
    )
    return apply_command(
        state, script, role, {"kind": kind, "args": args}, evidence_context=context
    )


def setup(script, steps=SETUP):
    state = create_initial_state(script)
    for role, kind, args in steps:
        state = run(state, script, role, kind, **args).state
    return state


def assert_rejected(state, script, role, kind, code, **args):
    original = state.model_dump_json()
    with pytest.raises(DomainError) as exc:
        run(state, script, role, kind, **args)
    assert exc.value.code == code
    assert state.model_dump_json() == original


def open_round(script):
    state = setup(script)
    return run(state, script, "b", "send_echo_request", replace_challenge_id=None).state


def verify_round(state, script):
    challenge = state.puzzles.l03.challenge
    state = run(
        state,
        script,
        "a",
        "return_echo_reply",
        challenge_id=challenge.id,
        beats=challenge.beats[::-1],
    ).state
    return run(state, script, "b", "verify_echo_reply", challenge_id=challenge.id).state


def test_complete_signal_and_persist_minimal_upstream_basis(signal_script):
    state = open_round(signal_script)
    beam = state.puzzles.l03.beam_contrast_confirmed
    assert beam.change.angle == 90 and beam.marked_version == 6
    assert beam.observation.change_id == beam.change.id
    assert (
        beam.observation.before_clear is False and beam.observation.after_clear is True
    )
    challenge = state.puzzles.l03.challenge
    assert challenge.beats == ("short", "long")
    state = verify_round(state, signal_script)
    assert state.puzzles.l03.verification.reply_id == state.puzzles.l03.reply.id
    result = run(state, signal_script, "b", "lock_signal", challenge_id=challenge.id)
    world = result.state
    assert (
        world.version == 11
        and world.scene_id == "repair"
        and world.fact("signal_locked") is True
    )
    assert world.puzzles.l03.active_evidence() == ()
    assert world.puzzles.l03.locked.challenge == challenge
    assert world.puzzles.l03.locked.accepted_version == world.version
    assert [event.subject_id for event in result.events].count("signal_locked") == 1
    world = run(world, signal_script, "b", "route_power", target="tower").state
    assert world.puzzles.l03.locked == result.state.puzzles.l03.locked
    assert_rejected(
        world,
        signal_script,
        "b",
        "lock_signal",
        "PUZZLE_COMPLETE",
        challenge_id=challenge.id,
    )


def test_contrast_rejects_angle_changes_missing_marks_and_stale_optics(signal_script):
    state = setup(signal_script, SETUP[:3])
    bad = run(state, signal_script, "a", "set_emitter", angle=90, pattern="pulse").state
    assert bad.puzzles.l03.optics_rev == state.puzzles.l03.optics_rev + 1
    assert bad.puzzles.l03.beam_change is None
    assert_rejected(
        bad,
        signal_script,
        "b",
        "send_echo_request",
        "PRECONDITION_NOT_MET",
        replace_challenge_id=None,
    )
    assert_rejected(bad, signal_script, "a", "mark_beam_change", "PRECONDITION_NOT_MET")
    marked = setup(signal_script, SETUP[:-1])
    assert_rejected(
        marked, signal_script, "a", "confirm_beam_contrast", "ROLE_FORBIDDEN"
    )
    assert_rejected(
        setup(signal_script, SETUP[:-2]),
        signal_script,
        "b",
        "confirm_beam_contrast",
        "PRECONDITION_NOT_MET",
    )
    changed = run(marked, signal_script, "b", "set_filter", filter="blue").state
    restored = run(changed, signal_script, "b", "set_filter", filter="amber").state
    assert (
        restored.puzzles.l03.beam_change is None
        and restored.puzzles.l03.beam_marked_version is None
    )
    assert_rejected(
        restored, signal_script, "b", "confirm_beam_contrast", "PRECONDITION_NOT_MET"
    )


@pytest.mark.parametrize(
    "kind,role",
    [
        ("send_echo_request", "a"),
        ("return_echo_reply", "b"),
        ("verify_echo_reply", "a"),
        ("lock_signal", "a"),
        ("mark_beam_change", "b"),
        ("confirm_beam_contrast", "a"),
    ],
)
def test_wrong_actor_is_rejected(signal_script, kind, role):
    assert_rejected(
        create_initial_state(signal_script), signal_script, role, kind, "ROLE_FORBIDDEN"
    )


def test_wrong_reply_leaves_same_challenge_and_replacement_rotates_beats(signal_script):
    state = open_round(signal_script)
    first = state.puzzles.l03.challenge
    assert_rejected(
        state,
        signal_script,
        "a",
        "return_echo_reply",
        "ECHO_REPLY_WRONG",
        challenge_id=first.id,
        beats=first.beats,
    )
    assert_rejected(
        state,
        signal_script,
        "b",
        "verify_echo_reply",
        "ECHO_STAGE_MISMATCH",
        challenge_id=first.id,
    )
    assert_rejected(state, signal_script, "b", "lock_signal", "INVALID_ARGUMENTS")
    assert_rejected(
        state,
        signal_script,
        "b",
        "send_echo_request",
        "EVIDENCE_STALE",
        replace_challenge_id=None,
    )
    state = verify_round(state, signal_script)
    state = run(
        state, signal_script, "b", "send_echo_request", replace_challenge_id=first.id
    ).state
    next_challenge = state.puzzles.l03.challenge
    assert next_challenge.id != first.id and next_challenge.beats == first.beats[::-1]
    assert state.puzzles.l03.reply is state.puzzles.l03.verification is None
    assert {entry.reason for entry in state.puzzles.l03.history} == {"replaced"}
    for old in (first.id, uuid5(NAMESPACE_URL, "foreign evidence")):
        assert_rejected(
            state,
            signal_script,
            "a",
            "return_echo_reply",
            "EVIDENCE_STALE",
            challenge_id=old,
            beats=first.beats[::-1],
        )


def test_restored_optics_never_reactivate_verified_challenge(signal_script):
    state = verify_round(open_round(signal_script), signal_script)
    original = state.puzzles.l03
    state = run(state, signal_script, "b", "set_filter", filter="blue").state
    state = run(state, signal_script, "b", "set_filter", filter="amber").state
    assert state.puzzles.l03.optics_rev == original.optics_rev + 2
    assert state.puzzles.l03.beam_contrast_confirmed == original.beam_contrast_confirmed
    assert not state.puzzles.l03.active_evidence()
    assert {item.kind for item in state.puzzles.l03.history} == {
        EvidenceKind.CHALLENGE,
        EvidenceKind.REPLY,
        EvidenceKind.ECHO_VERIFICATION,
    }
    assert_rejected(
        state,
        signal_script,
        "b",
        "lock_signal",
        "EVIDENCE_STALE",
        challenge_id=original.challenge.id,
    )
    assert (
        project_save(state, signal_script, "a").personal.lighthouse_signal.phase
        == "invalidated"
    )
    state = run(
        state, signal_script, "b", "send_echo_request", replace_challenge_id=None
    ).state
    assert state.puzzles.l03.challenge.beats == ("long", "short")


def test_repeated_wrong_requests_and_reasonable_replacements_fit_capacity(
    signal_script,
):
    state = open_round(signal_script)
    for _ in range(24):
        old = state.puzzles.l03.challenge
        assert_rejected(
            state,
            signal_script,
            "a",
            "return_echo_reply",
            "ECHO_REPLY_WRONG",
            challenge_id=old.id,
            beats=old.beats,
        )
        state = run(
            state, signal_script, "b", "send_echo_request", replace_challenge_id=old.id
        ).state
    state = verify_round(state, signal_script)
    state = run(
        state,
        signal_script,
        "b",
        "lock_signal",
        challenge_id=state.puzzles.l03.challenge.id,
    ).state
    assert state.version == 35 < 512
