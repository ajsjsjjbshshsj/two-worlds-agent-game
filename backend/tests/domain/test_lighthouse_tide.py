from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest

from tests.domain.test_lighthouse_signal import (
    assert_rejected,
    open_round,
    run,
    verify_round,
)
from twoworlds.content import loader
from twoworlds.domain.projection import project_save


@pytest.fixture
def script():
    return loader.ScriptLoader(Path(loader.__file__).parent / "scripts").load(
        "lighthouse", "1.2.0"
    )


def locked(script):
    state = verify_round(open_round(script), script)
    return run(
        state, script, "b", "lock_signal", challenge_id=state.puzzles.l03.challenge.id
    ).state


CLOCK_STEPS = (
    ("b", "route_power", {"target": "tower"}),
    ("a", "inspect", {"target": "clock_gears"}),
    ("b", "stabilize_supply", {"mode": "steady"}),
    ("a", "align_clock_index", {"position": "rest"}),
    ("a", "repair_clock", {"mode": "steady"}),
)


def repaired(script):
    state = locked(script)
    for role, kind, args in CLOCK_STEPS:
        state = run(state, script, role, kind, **args).state
    assert state.version == 16
    return state


def submit(state, script, key="tide_register"):
    state = run(state, script, "a", "inspect_tide_record", record_key=key).state
    return run(
        state, script, "a", "submit_tide_range", reading_id=state.puzzles.l05.reading.id
    ).state


def scan(state, script, mode):
    return run(state, script, "b", "scan_tide_sweep", mode=mode).state


def refs(state):
    tide = state.puzzles.l05
    return {"range_id": tide.tide_range.id, "scan_id": tide.scan.id}


def verify(state, script):
    return run(state, script, "b", "verify_tide_sweep", **refs(state)).state


@pytest.mark.parametrize("ending", ["guide_now", "wait_tide"])
def test_clock_and_tide_normal_path(script, ending):
    state = verify(scan(submit(repaired(script), script), script, "coastal"), script)
    assert state.puzzles.l04.calibrated.accepted_version == 15
    tide = state.puzzles.l05
    assert tide.rescan.window == "middle"
    assert tide.rescan.id != tide.scan.id
    assert tide.rescan.continuous_sections == (True, True, True)
    assert tide.verification.rescan_id == tide.rescan.id
    result = run(
        state, script, "b", "confirm_route", verification_id=tide.verification.id
    )
    state = result.state
    assert state.scene_id == "decision"
    assert state.fact("route_confirmed")
    assert not state.puzzles.l05.active_evidence()
    assert state.puzzles.l05.confirmed.rescan == tide.rescan
    assert state.puzzles.l05.confirmed.accepted_version == 21
    assert [event.subject_id for event in result.events].count("route_confirmed") == 1
    assert_rejected(
        state,
        script,
        "b",
        "confirm_route",
        "PUZZLE_COMPLETE",
        verification_id=tide.verification.id,
    )
    for role in ("a", "b"):
        state = run(state, script, role, "vote_ending", choice=ending).state
    assert state.ending_id == ending
    assert state.version == 23


def test_requires_real_calibration(script):
    state = locked(script)
    assert_rejected(
        state, script, "a", "align_clock_index", "CLOCK_UNPOWERED", position="rest"
    )
    state = run(state, script, "b", "route_power", target="tower").state
    assert_rejected(
        state, script, "a", "align_clock_index", "TOOLS_NOT_READY", position="rest"
    )
    state = run(state, script, "a", "inspect", target="clock_gears").state
    assert_rejected(
        state,
        script,
        "a",
        "align_clock_index",
        "CLOCK_SUPPLY_UNSTABLE",
        position="rest",
    )
    assert_rejected(
        state, script, "a", "repair_clock", "CLOCK_NOT_CALIBRATED", mode="steady"
    )
    state = run(state, script, "b", "stabilize_supply", mode="steady").state
    assert_rejected(
        state,
        script,
        "a",
        "align_clock_index",
        "CLOCK_ALIGNMENT_WRONG",
        position="scratch",
    )
    assert_rejected(
        state, script, "b", "align_clock_index", "ROLE_FORBIDDEN", position="rest"
    )
    state = run(state, script, "a", "align_clock_index", position="rest").state
    state = run(state, script, "b", "stabilize_supply", mode="direct").state
    assert_rejected(
        state, script, "a", "repair_clock", "CLOCK_NOT_CALIBRATED", mode="steady"
    )
    assert state.puzzles.l04.calibrated


@pytest.mark.parametrize(
    ("archive", "mode", "code", "windows"),
    [
        (
            "tide_register",
            "quick",
            "TIDE_OVERLAP_AMBIGUOUS",
            ("early", "middle", "late"),
        ),
        ("tide_register", "outer", "TIDE_NO_OVERLAP", ("late",)),
        ("early_note", "quick", "TIDE_RESCAN_FAILED", ("early", "middle", "late")),
    ],
)
def test_recoverable_scan_failures(script, archive, mode, code, windows):
    state = scan(submit(repaired(script), script, archive), script, mode)
    assert state.puzzles.l05.scan.windows == windows
    assert_rejected(state, script, "b", "verify_tide_sweep", code, **refs(state))
    assert_rejected(state, script, "b", "scan_tide_sweep", "NO_STATE_CHANGE", mode=mode)
    assert state.puzzles.l05.verification is None


def test_power_and_dependency_changes_keep_only_valid_evidence(script):
    state = verify(scan(submit(repaired(script), script), script, "coastal"), script)
    before = state.puzzles.l05
    cut = run(state, script, "b", "route_power", target="shore").state
    assert cut.puzzles.l05.tide_config_rev == before.tide_config_rev + 1
    assert cut.fact("clock_repaired") and cut.fact("clock_calibrated")
    assert cut.puzzles.l05.submitted_reading == before.submitted_reading
    assert cut.puzzles.l05.tide_range == before.tide_range
    assert cut.puzzles.l05.scan is cut.puzzles.l05.verification is None
    assert_rejected(
        cut,
        script,
        "b",
        "confirm_route",
        "EVIDENCE_STALE",
        verification_id=before.verification.id,
    )
    state = run(cut, script, "a", "inspect_tide_record", record_key="early_note").state
    assert state.puzzles.l05.submitted_reading == before.submitted_reading
    assert state.puzzles.l05.tide_config_rev == cut.puzzles.l05.tide_config_rev
    restored = run(state, script, "b", "route_power", target="tower").state
    assert restored.puzzles.l05.tide_config_rev == before.tide_config_rev + 2
    assert_rejected(
        restored,
        script,
        "b",
        "confirm_route",
        "EVIDENCE_STALE",
        verification_id=before.verification.id,
    )
    state = run(restored, script, "b", "stabilize_supply", mode="direct").state
    state = scan(state, script, "coastal")
    assert_rejected(
        state, script, "b", "verify_tide_sweep", "TIDE_RESCAN_FAILED", **refs(state)
    )
    state = run(state, script, "b", "stabilize_supply", mode="steady").state
    assert state.puzzles.l05.scan is None
    state = verify(scan(state, script, "coastal"), script)
    verified = state.puzzles.l05
    state = run(
        state, script, "a", "submit_tide_range", reading_id=verified.reading.id
    ).state
    assert state.puzzles.l05.verification is None
    assert state.puzzles.l05.scan == verified.scan
    assert state.puzzles.l05.tide_config_rev == verified.tide_config_rev
    assert_rejected(
        state,
        script,
        "b",
        "confirm_route",
        "EVIDENCE_STALE",
        verification_id=verified.verification.id,
    )


def test_role_and_scope_and_capacity(script):
    state = submit(repaired(script), script)
    assert_rejected(
        state,
        script,
        "b",
        "inspect_tide_record",
        "ROLE_FORBIDDEN",
        record_key="tide_register",
    )
    assert_rejected(
        state, script, "a", "scan_tide_sweep", "ROLE_FORBIDDEN", mode="coastal"
    )
    assert_rejected(
        state, script, "b", "confirm_route", "INVALID_ARGUMENTS", window="middle"
    )
    assert_rejected(
        state,
        script,
        "b",
        "confirm_route",
        "EVIDENCE_STALE",
        verification_id=uuid5(NAMESPACE_URL, "different-save"),
    )
    assert_rejected(
        state,
        script,
        "a",
        "inspect_tide_record",
        "TIDE_RECORD_UNAVAILABLE",
        record_key="secret",
    )
    for _ in range(12):
        state = scan(state, script, "quick")
        assert_rejected(
            state,
            script,
            "b",
            "verify_tide_sweep",
            "TIDE_OVERLAP_AMBIGUOUS",
            **refs(state),
        )
        state = verify(scan(state, script, "coastal"), script)
    tide = state.puzzles.l05
    assert (
        "已提交" not in project_save(state, script, "b").personal.lighthouse_tide.status
    )
    assert state.version == 54
    assert (
        run(
            state, script, "b", "confirm_route", verification_id=tide.verification.id
        ).state.version
        == 55
    )
