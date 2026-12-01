import { describe, expect, it, vi } from 'vitest'
import { cutsceneMedia, cutscenes } from '../src/3d/cutscenes/catalog'
import { CutsceneScheduler } from '../src/3d/cutscenes/scheduler'
import { CausalPerformance } from '../src/services/causal-performance'
import {
  parseGame,
  type GameSnapshot,
  type LighthouseSignal,
  type LighthouseTide,
} from '../src/types/game'
import { game } from './game-fixture'

type Role = GameSnapshot['role']
const initial = parseGame(game())
function cue(id: string, assets: GameSnapshot['presentation']['cues'][number]['assets'] = []) {
  return { id, alt_text: id, assets }
}
function shot(
  version: number,
  role: Role,
  scene_id = 'calibration',
  cues = ['a_emitter_setting', 'b_receiver_setting'],
): GameSnapshot {
  return {
    ...initial,
    id: 'save_light',
    version,
    role,
    scene_id,
    script_id: 'lighthouse',
    script_version: '1.2.0',
    from_realtime: true,
    presentation: { background: null, cues: cues.map((id) => cue(id)) },
  }
}
function signal(
  snapshot: GameSnapshot,
  phase: LighthouseSignal['phase'],
  id: string | null = null,
) {
  snapshot.personal = {
    ...snapshot.personal,
    lighthouse_signal: {
      phase,
      challenge_id: id,
      beats: id ? ['short', 'long'] : null,
      commands: [],
      contrast_marked: true,
      contrast_confirmed: false,
    },
  }
  return snapshot
}
function tide(snapshot: GameSnapshot, patch: Partial<LighthouseTide>) {
  snapshot.personal = {
    ...snapshot.personal,
    lighthouse_tide: {
      phase: 'collecting',
      powered: true,
      calibrated: true,
      stale: false,
      status: 'status',
      commands: [],
      reading_id: null,
      range_id: null,
      scan_id: null,
      verification_id: null,
      ...patch,
    },
  }
  return snapshot
}
function event(snapshot: GameSnapshot, kind: string, subject_id = kind) {
  snapshot.public = {
    ...snapshot.public,
    recap: {
      ...snapshot.public.recap,
      milestones: [{ version: snapshot.version, ordinal: 1, kind, subject_id, text: 'milestone' }],
    },
  }
  return snapshot
}
const scheduler = () => new CutsceneScheduler(cutscenes)

describe('Lighthouse cutscene admission', () => {
  it('recognizes light changes from A’s own device and B’s permitted visual projection', () => {
    const a = scheduler(),
      b = scheduler()
    function keeper(version: number, pattern: string) {
      const snapshot = signal(shot(version, 'a'), 'idle')
      snapshot.personal.devices = { emitter: { pattern } }
      return snapshot
    }
    function observer(version: number, value: string) {
      const snapshot = signal(shot(version, 'b'), 'idle')
      snapshot.personal.devices = {}
      snapshot.presentation.visual_state = [{ id: 'beam_quality', value }]
      return snapshot
    }
    a.update(keeper(4, 'steady'), 1)
    b.update(observer(4, 'blurred'), 1)
    a.update(keeper(5, 'pulse'), 1)
    b.update(observer(5, 'clear'), 1)
    expect(a.startNext()?.job).toMatchObject({ role: 'a', shot_id: 'l03_light_a' })
    expect(b.startNext()?.job).toMatchObject({ role: 'b', shot_id: 'l03_light_b' })
  })

  it.each(['a', 'b'] as const)('admits each L03 stage only with the current %s cue', (role) => {
    const player = scheduler()
    const own = role === 'a' ? 'a_emitter_setting' : 'b_receiver_setting'
    const other = role === 'a' ? 'b_receiver_setting' : 'a_emitter_setting'
    player.update(signal(shot(7, role), 'idle'), 1)
    player.update(signal(shot(8, role, 'calibration', [other]), 'open', 'open_one'), 1)
    expect(player.startNext()).toBeNull()
    const reply = signal(shot(9, role, 'calibration', [own]), 'responded', 'open_one')
    player.update(reply, 1)
    const active = player.startNext()!
    expect(active.job.shot_id).toBe('l03_responded_' + role)
    expect(cutsceneMedia(reply, active.job)?.text).not.toContain('短')
    player.update({ ...reply, restored: true }, 1)
    expect(player.state.queued).toEqual([])
    player.update(signal(shot(10, role), 'verified', 'open_one'), 1)
    expect(active.signal.aborted).toBe(true)
    const next = player.startNext()!
    expect(next.job.shot_id).toBe('l03_verified_' + role)
    expect(player.finish(active, 'completed')).toBe(false)
    expect(player.state.active).toBe(next)
  })

  it('uses new evidence IDs in version order and drops invalidation and restored scans', () => {
    const observer = scheduler()
    const scan = (version: number, patch: Partial<LighthouseTide>) =>
      tide(shot(version, 'b', 'repair', ['b_scan_ready']), patch)
    observer.update(scan(17, {}), 1)
    observer.update(scan(18, { range_id: 'range_one' }), 1)
    expect(observer.startNext()).toBeNull()
    observer.update(scan(19, { scan_id: 'scan_one' }), 1)
    observer.update(
      scan(20, { scan_id: 'scan_one', phase: 'verified', verification_id: 'check_one' }),
      1,
    )
    expect(observer.state.queued.map(({ shot_id }) => shot_id)).toEqual([
      'l05_scan_b',
      'l05_verify_b',
    ])
    const old = observer.startNext()!
    observer.update(scan(21, { powered: false, phase: 'wait_power' }), 1)
    expect(old.signal.aborted).toBe(true)
    expect(observer.startNext()).toBeNull()
    observer.update(scan(22, {}), 1)
    expect(observer.startNext()).toBeNull()
    observer.update({ ...scan(23, { scan_id: 'restored_scan' }), restored: true }, 1)
    expect(observer.startNext()).toBeNull()
    observer.update(scan(24, { scan_id: 'scan_two' }), 1)
    expect(observer.startNext()?.job).toMatchObject({ shot_id: 'l05_scan_b', accepted_version: 24 })
  })

  it('uses A’s authorized range and B’s distinct sound without exposing raw evidence', () => {
    const a = scheduler(),
      b = scheduler()
    a.update(tide(shot(17, 'a', 'repair', ['a_clock_repaired']), {}), 1)
    const keeper = tide(shot(18, 'a', 'repair', ['a_clock_repaired']), {
      range_id: 'range_a',
      submitted: '私人窗口',
    })
    a.update(keeper, 1)
    const aJob = a.startNext()!.job
    expect(aJob.shot_id).toBe('l05_range_a')
    expect(cutsceneMedia(keeper, aJob)?.text).not.toContain('私人窗口')
    b.update(tide(shot(18, 'b', 'repair', ['b_scan_ready']), {}), 1)
    const observer = tide(shot(19, 'b', 'repair', ['b_scan_ready']), {
      scan_id: 'scan_b',
      scan: '私人读数',
    })
    observer.presentation.cues = [
      cue('b_scan_ready', [
        { asset_id: 'scan_ready', kind: 'sfx', alt_text: '准备就绪', transcript: null },
      ]),
    ]
    b.update(observer, 1)
    const bJob = b.startNext()!.job
    expect(cutsceneMedia(observer, bJob)).toMatchObject({
      audio: { asset_id: 'scan_ready' },
      video: null,
    })
    expect(cutsceneMedia(keeper, bJob)).toBeNull()
    expect(cutsceneMedia(observer, aJob)).toBeNull()
    expect(
      cutsceneMedia(
        { ...observer, presentation: { ...observer.presentation, operation_sfx: ['scan_ready'] } },
        bJob,
      )?.audio,
    ).toBeUndefined()
  })

  it.each(['a', 'b'] as const)(
    'binds lock, route and shared ending to exact milestone and %s scope',
    (role) => {
      const player = scheduler()
      player.update(shot(10, role), 1)
      player.update(event(shot(11, role, 'repair', [role + '_signal_locked']), 'signal_locked'), 1)
      const locked = player.startNext()!
      expect(locked.job.cue_id).toBe(role + '_signal_locked')
      player.update(shot(24, role, 'repair'), 1)
      expect(locked.signal.aborted).toBe(true)
      player.update(
        event(shot(25, role, 'decision', [role + '_decision_ambience']), 'route_confirmed'),
        1,
      )
      const routed = player.startNext()!
      expect(routed.job.cue_id).toBe(role + '_decision_ambience')
      const ending = event(
        shot(26, role, 'completed', [role + '_guide_now', role + '_wait_tide']),
        'game_completed',
        'wait_tide',
      )
      player.update(ending, 1)
      expect(routed.signal.aborted).toBe(true)
      const completed = player.startNext()!
      expect(completed.job.cue_id).toBe(role + '_wait_tide')
      player.update({ ...ending, id: 'save_another' }, 1)
      expect(completed.signal.aborted).toBe(true)
      player.update({ ...ending, role: role === 'a' ? 'b' : 'a' }, 2)
      expect(player.startNext()).toBeNull()
      expect(player.finish(completed, 'completed')).toBe(false)
    },
  )

  it('keeps legacy SVG ending for old Lighthouse versions and hands off 1.2.0', () => {
    const play = vi.fn().mockResolvedValue(undefined)
    const old = new CausalPerformance(play)
    const current = new CausalPerformance(play)
    const previous = shot(25, 'a', 'decision')
    const final = { ...shot(26, 'a', 'completed', ['a_wait_tide']), completed: true }
    final.public = { ...final.public, ending: 'wait_tide' }
    current.update(previous, 1)
    current.update(final, 1)
    expect(play).not.toHaveBeenCalled()
    old.update({ ...previous, script_version: '1.1.0' }, 1)
    old.update({ ...final, script_version: '1.1.0' }, 1)
    expect(play).toHaveBeenCalledOnce()
  })
})
