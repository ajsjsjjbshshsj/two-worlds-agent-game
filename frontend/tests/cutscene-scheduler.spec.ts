import { describe, expect, it, vi } from 'vitest'
import { CutsceneScheduler, type CutsceneDeclaration } from '../src/3d/cutscenes/scheduler'
import { parseGame, type GameSnapshot } from '../src/types/game'
import { game } from './game-fixture'

const scene = 'boarding'
const milestone = { kind: 'rail_installed', subject_id: 'rail_installed' }
const declaration: CutsceneDeclaration = {
  script_id: 'starline',
  script_version: '1.2.0',
  role: 'a',
  scene_id: scene,
  cue_id: 'rail_wide',
  milestone,
}

function frame(version: number, patch: Partial<GameSnapshot> = {}): GameSnapshot {
  const source = game()
  return {
    ...parseGame({
      ...source,
      script_id: 'starline',
      script_version: '1.2.0',
      scene_id: scene,
      version,
      public: {
        ...source.public,
        recap: {
          milestones: [{ ...milestone, version, ordinal: 1, text: '导轨已安装' }],
        },
      },
      presentation: {
        ...source.presentation,
        cues: ['rail_wide', 'rail_close'].map((id) => ({
          id,
          alt_text: '安装完成',
          assets: [],
        })),
      },
    }),
    ...patch,
  }
}

function start(declarations = [declaration]) {
  const scheduler = new CutsceneScheduler(declarations)
  scheduler.update(frame(22), 1)
  return scheduler
}

describe('snapshot admission', () => {
  it('uses the first snapshot as a baseline even with a live source', () => {
    const scheduler = new CutsceneScheduler([declaration])
    scheduler.update(frame(23, { from_command: true }), 1)
    expect(scheduler.startNext()).toBeNull()
  })

  it.each(['from_command', 'from_realtime'] as const)(
    'queues a consecutive confirmed version through %s and deduplicates the other delivery',
    (source) => {
      const scheduler = start()
      const update = frame(23, { [source]: true })
      scheduler.update(update, 1)
      scheduler.update(frame(23, { from_realtime: true }), 1)
      const playback = scheduler.startNext()!
      expect(playback.job).toMatchObject({
        save_id: 'save_one',
        script_id: 'starline',
        script_version: '1.2.0',
        scene_id: scene,
        role: 'a',
        accepted_version: 23,
        cue_id: 'rail_wide',
      })
      expect(scheduler.startNext()).toBeNull()
      expect(scheduler.finish(playback, 'completed')).toBe(true)
      scheduler.update(update, 1)
      expect(scheduler.startNext()).toBeNull()
      scheduler.update(frame(24, { [source]: true }), 1)
      expect(scheduler.startNext()?.job.key).not.toBe(playback.job.key)
    },
  )

  it.each([
    ['initial WebSocket frame', { from_realtime: true, restored: true }],
    ['duplicate HTTP receipt', { restored: true }],
    ['HTTP read', {}],
  ] as const)('uses %s for restoration only', (_name, source) => {
    const scheduler = start()
    scheduler.update(frame(23, source), 1)
    scheduler.update(frame(23, { from_realtime: true }), 1)
    expect(scheduler.startNext()).toBeNull()
    scheduler.update(frame(24, { from_realtime: true }), 1)
    expect(scheduler.startNext()?.job.accepted_version).toBe(24)
  })

  it('drops a version jump and ignores older updates without reversing the baseline', () => {
    const scheduler = start()
    scheduler.update(frame(25, { from_realtime: true }), 1)
    scheduler.update(frame(24, { from_realtime: true }), 1)
    expect(scheduler.startNext()).toBeNull()
    scheduler.update(frame(26, { from_realtime: true }), 1)
    expect(scheduler.startNext()?.job.accepted_version).toBe(26)
  })

  it('requires a current-version structured milestone and an authorized cue', () => {
    const scheduler = start([{ ...declaration, role: 'b' }, declaration])
    const current = frame(23, { from_realtime: true })
    scheduler.update({ ...current, presentation: { ...current.presentation, cues: [] } }, 1)
    scheduler.update(frame(24, { from_command: true, public: current.public }), 1)
    const mismatch = frame(25, { from_command: true })
    mismatch.public.recap.milestones[0]!.subject_id = 'bridge_1'
    scheduler.update(mismatch, 1)
    expect(scheduler.startNext()).toBeNull()
    scheduler.update(frame(26, { from_command: true }), 1)
    expect(scheduler.startNext()?.job.role).toBe('a')
  })

  it('retains the destination cue of a confirmed cross-scene transition', () => {
    const scheduler = new CutsceneScheduler([declaration])
    scheduler.update(frame(22, { scene_id: 'survey' }), 1)
    scheduler.update(frame(23, { from_command: true }), 1)
    expect(scheduler.startNext()?.job.scene_id).toBe('boarding')
  })
})

describe('queue and lifecycle', () => {
  const declarations = [declaration, { ...declaration, cue_id: 'rail_close' }, declaration]

  it('completes normally without aborting and then starts the next cue', () => {
    const scheduler = start(declarations)
    scheduler.update(frame(23, { from_command: true }), 1)
    const playback = scheduler.startNext()!
    const onAbort = vi.fn()
    playback.signal.addEventListener('abort', onAbort)

    expect(scheduler.finish(playback, 'completed')).toBe(true)
    expect(playback.signal.aborted).toBe(false)
    expect(onAbort).not.toHaveBeenCalled()
    expect(scheduler.state.lastResult).toEqual({ job: playback.job, outcome: 'completed' })

    const next = scheduler.startNext()!
    expect(next.job.cue_id).toBe('rail_wide')
    expect(scheduler.finish(playback, 'failed')).toBe(false)
    expect(scheduler.state.active).toBe(next)
  })

  it('sorts by accepted version then cue id and drains after skip and failure', () => {
    const scheduler = start(declarations)
    scheduler.update(frame(23, { from_command: true }), 1)
    scheduler.update(frame(24, { from_realtime: true }), 1)
    expect(scheduler.state.queued.map((job) => [job.accepted_version, job.cue_id])).toEqual([
      [23, 'rail_close'],
      [23, 'rail_wide'],
      [24, 'rail_close'],
      [24, 'rail_wide'],
    ])
    const first = scheduler.startNext()!
    const lateResult = vi.fn(() => scheduler.finish(first, 'completed'))
    first.signal.addEventListener('abort', lateResult)
    expect(scheduler.finish(first, 'skipped')).toBe(true)
    expect(first.signal.aborted).toBe(true)
    expect(lateResult).toHaveReturnedWith(false)
    expect(scheduler.state.lastResult).toMatchObject({ outcome: 'skipped', job: first.job })
    const second = scheduler.startNext()!
    expect(second.job.cue_id).toBe('rail_wide')
    expect(scheduler.finish(first, 'completed')).toBe(false)
    expect(scheduler.state.active).toBe(second)
    expect(scheduler.finish(second, 'failed')).toBe(true)
    expect(second.signal.aborted).toBe(true)
    expect(scheduler.state.lastResult?.outcome).toBe('failed')
    const third = scheduler.startNext()!
    expect(third.job.accepted_version).toBe(24)
    scheduler.finish(third, 'completed')
    expect(scheduler.state.lastResult?.outcome).toBe('completed')
    expect(scheduler.startNext()?.job.cue_id).toBe('rail_wide')
  })

  it.each([
    ['save', { id: 'save_other' }, 1],
    ['role', { role: 'b' }, 1],
    ['script', { script_id: 'lighthouse' }, 1],
    ['script version', { script_version: '1.1.0' }, 1],
    ['scene', { scene_id: 'decision' }, 1],
    ['session generation', {}, 2],
  ] as const)('invalidates active and queued work on %s change', (_name, patch, generation) => {
    const scheduler = start(declarations)
    scheduler.update(frame(23, { from_realtime: true }), 1)
    const active = scheduler.startNext()!
    scheduler.update(frame(24, { from_command: true, ...patch }), generation)
    expect(active.signal.aborted).toBe(true)
    expect(scheduler.state).toMatchObject({ active: null, queued: [] })
    expect(scheduler.finish(active, 'completed')).toBe(false)
  })

  it('ignores a stale session snapshot and its late callbacks', () => {
    const scheduler = start(declarations)
    scheduler.update(frame(23, { from_command: true }), 1)
    const old = scheduler.startNext()!
    scheduler.update(frame(23), 2)
    scheduler.update(frame(24, { from_realtime: true }), 2)
    const current = scheduler.startNext()
    scheduler.update(frame(25, { from_command: true }), 1)
    expect(scheduler.finish(old, 'failed')).toBe(false)
    expect(scheduler.state.active).toBe(current)
  })

  it('remembers consumed cue identities when returning to a save', () => {
    const scheduler = start()
    scheduler.update(frame(23, { from_command: true }), 1)
    const old = scheduler.startNext()!
    scheduler.update(frame(1, { id: 'save_other' }), 1)
    scheduler.update(frame(22), 1)
    scheduler.update(frame(23, { from_realtime: true }), 1)
    expect(scheduler.startNext()).toBeNull()
    expect(old.signal.aborted).toBe(true)
    scheduler.update(frame(24, { from_realtime: true }), 1)
    expect(scheduler.startNext()?.job.accepted_version).toBe(24)
  })

  it('cancels existing work when an HTTP recovery jumps ahead in the same scene', () => {
    const scheduler = start(declarations)
    scheduler.update(frame(23, { from_command: true }), 1)
    const old = scheduler.startNext()!
    scheduler.update(frame(25, { restored: true }), 1)
    expect(old.signal.aborted).toBe(true)
    expect(scheduler.state).toMatchObject({ active: null, queued: [] })
    expect(scheduler.finish(old, 'completed')).toBe(false)
    scheduler.update(frame(26, { from_realtime: true }), 1)
    expect(scheduler.startNext()?.job.accepted_version).toBe(26)
  })

  it.each(['background', 'reduced-motion', 'disconnected'] as const)(
    'cancels the active queue during %s and consumes missed versions',
    (reason) => {
      const scheduler = start(declarations)
      scheduler.update(frame(23, { from_command: true }), 1)
      const old = scheduler.startNext()!
      scheduler.setBlocked(reason, true)
      scheduler.update(frame(24, { from_realtime: true }), 1)
      expect(old.signal.aborted).toBe(true)
      expect(scheduler.state).toMatchObject({
        active: null,
        queued: [],
        lastResult: { outcome: 'cancelled' },
      })
      scheduler.setBlocked(reason, false)
      scheduler.update(frame(24, { from_realtime: true }), 1)
      expect(scheduler.startNext()).toBeNull()
      scheduler.update(frame(25, { from_realtime: true }), 1)
      const current = scheduler.startNext()
      expect(current?.job.accepted_version).toBe(25)
      expect(scheduler.finish(old, 'completed')).toBe(false)
      expect(scheduler.state.active).toBe(current)
    },
  )

  it('keeps independent blockers and establishes a baseline after an unobserved gap', () => {
    const scheduler = start()
    scheduler.setBlocked('background', true)
    scheduler.setBlocked('reduced-motion', true)
    scheduler.setBlocked('background', false)
    scheduler.update(frame(23, { from_realtime: true }), 1)
    expect(scheduler.startNext()).toBeNull()
    scheduler.setBlocked('reduced-motion', false)
    scheduler.update(frame(24, { from_realtime: true }), 1)
    expect(scheduler.startNext()).toBeNull()
    scheduler.update(frame(25, { from_realtime: true }), 1)
    expect(scheduler.startNext()?.job.accepted_version).toBe(25)
  })

  it('cancels revoked cues in the same scene and prevents callbacks resurrecting them', () => {
    const scheduler = start(declarations)
    scheduler.update(frame(23, { from_command: true }), 1)
    const active = scheduler.startNext()!
    const next = frame(24, { from_realtime: true })
    scheduler.update({ ...next, presentation: { ...next.presentation, cues: [] } }, 1)
    expect(active.signal.aborted).toBe(true)
    expect(scheduler.state.queued).toEqual([])
    expect(scheduler.finish(active, 'completed')).toBe(false)
  })

  it('disposes the page scheduler and rejects later updates and callbacks', () => {
    const scheduler = start()
    scheduler.update(frame(23, { from_command: true }), 1)
    const playback = scheduler.startNext()!
    scheduler.dispose()
    scheduler.update(frame(24, { from_realtime: true }), 1)
    expect(playback.signal.aborted).toBe(true)
    expect(scheduler.finish(playback, 'completed')).toBe(false)
    expect(scheduler.startNext()).toBeNull()
  })
})
