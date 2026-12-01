import { BufferGeometry, Group, Mesh, MeshBasicMaterial, Vector3 } from 'three'
import { createPinia, disposePinia, setActivePinia } from 'pinia'
import { expect, it, vi } from 'vitest'
import { createStarlineEffects } from '../src/3d/scenes/starline-effects'
import {
  starlineCue,
  starlineLiveView,
  type StarlineLiveView,
} from '../src/3d/scenes/starline-live'
import { parseGame, type GameSnapshot } from '../src/types/game'
import { useGameStore } from '../src/stores/game'
import { useIdentityStore } from '../src/stores/identity'
import { json, me } from './fixtures'
import { game } from './game-fixture'

const before: StarlineLiveView = {
  scope: 'one',
  version: 6,
  fresh: false,
  scene: 'survey',
  echoVerified: false,
  phase: 'no_batch',
  segment: null,
  local: { role: 'a', baffle: 'stowed', marker: null },
}
const after: StarlineLiveView = { ...before, version: 7, echoVerified: true, fresh: true }

it('copies only role-specific visual fields and shared progress from existing projections', () => {
  const snapshot = parseGame({ ...game(), script_id: 'starline', script_version: '1.2.0' })
  const common = {
    phase: 'collecting',
    ready: true,
    reference_set: true,
    near_done: true,
    far_done: false,
    segment: null,
    commands: [],
  } as const
  const sourceA: GameSnapshot = {
    ...snapshot,
    role: 'a',
    personal: {
      ...snapshot.personal,
      starline_echo: {
        role: 'a',
        position: 'damped',
        verified: true,
        commands: [],
        options: [],
        maintenance_hint: 'A ONLY',
      },
      starline_survey: {
        ...common,
        commands: [],
        role: 'a',
        maintenance_map: 'PRIVATE MAP',
        selected_marker: 'one',
        markers: [{ key: 'one', label: 'ANCHOR', detail: 'PIN DETAIL' }],
      },
    },
  }
  const samples = [1, 2, 3, 4, 5, 4, 3, 2, 1]
  const sourceB: GameSnapshot = {
    ...snapshot,
    role: 'b',
    personal: {
      ...snapshot.personal,
      starline_echo: {
        role: 'b',
        verified: true,
        commands: [],
        shape: 'track_peak',
        samples,
        readout: 'B ONLY',
      },
      starline_survey: {
        ...common,
        commands: [],
        role: 'b',
        batch_id: 'PRIVATE BATCH',
        reference_id: 'REFERENCE',
        near: { id: 'SAMPLE', aim: 'NEAR', segments: ['bridge_1'] },
        far: null,
        verification_id: null,
        near_options: [],
        far_options: [],
      },
    },
  }
  const a = starlineLiveView(sourceA)
  const b = starlineLiveView(sourceB)
  expect(a?.local).toEqual({ role: 'a', baffle: 'damped', marker: 0 })
  expect(b?.local).toEqual({
    role: 'b',
    shape: 'track_peak',
    samples: [1, 2, 3, 4, 5, 4, 3, 2, 1],
    near: true,
    far: false,
  })
  samples[0] = 99
  expect(b?.local).toMatchObject({ samples: [1, 2, 3, 4, 5, 4, 3, 2, 1] })
  expect(JSON.stringify([a, b])).not.toMatch(/PRIVATE|PIN DETAIL|bridge_1|ONLY/)
  expect(starlineLiveView({ ...sourceA, role: 'b' })).toBeNull()
  expect(starlineLiveView({ ...sourceA, script_version: '1.1.0' })).toBeNull()
  expect(starlineLiveView({ ...sourceA, from_realtime: true, restored: true })?.fresh).toBe(false)
  expect(starlineLiveView({ ...sourceA, from_command: true })?.fresh).toBe(true)
})

it('plays only new consecutive confirmed changes in the current save and scene', () => {
  expect(starlineCue(null, after)).toBeUndefined()
  expect(starlineCue(before, after)).toBe('echo-verified')
  expect(starlineCue(after, after)).toBeUndefined()
  expect(starlineCue(before, { ...after, version: 8 })).toBeUndefined()
  expect(starlineCue(before, { ...after, fresh: false })).toBeUndefined()
  expect(starlineCue(before, { ...after, scope: 'another save' })).toBeUndefined()
  expect(starlineCue(before, { ...after, scene: 'decision' })).toBeUndefined()
  const published: StarlineLiveView = { ...after, phase: 'published', segment: 'bridge_2' }
  expect(starlineCue(after, { ...published, version: 8 })).toBe('published')
  expect(
    starlineCue(published, { ...published, scene: 'boarding', version: 8, phase: 'installed' }),
  ).toBe('installed')
})

it.each(['first', 'duplicate', 'retry-first', 'retry-duplicate'] as const)(
  'renders the installed rail state without replaying a %s receipt',
  async (delivery) => {
    const initial = {
      ...game(),
      script_id: 'starline',
      script_version: '1.2.0',
      scene_id: 'survey',
      version: 22,
      personal: {
        ...game().personal,
        starline_echo: {
          role: 'a',
          position: 'damped',
          verified: true,
          commands: [],
          options: [],
          maintenance_hint: null,
        },
        starline_survey: {
          role: 'a',
          phase: 'published',
          commands: ['install_rail'],
          ready: true,
          reference_set: true,
          near_done: true,
          far_done: true,
          segment: 'bridge_2',
          maintenance_map: null,
          selected_marker: null,
          markers: [],
        },
      },
    }
    const installed = {
      ...initial,
      version: 23,
      scene_id: 'boarding',
      personal: {
        ...initial.personal,
        starline_survey: { ...initial.personal.starline_survey, phase: 'installed', commands: [] },
      },
    }
    const pinia = createPinia()
    setActivePinia(pinia)
    const identity = useIdentityStore()
    identity.account = me.account
    identity.initialized = true
    const store = useGameStore()
    const fetch = vi.fn().mockResolvedValueOnce(json(initial))
    if (delivery.startsWith('retry-')) fetch.mockRejectedValueOnce(new Error('response lost'))
    fetch.mockImplementationOnce(async (_url, options) =>
      json({
        receipt: {
          request_id: JSON.parse(options.body).request_id,
          status: 'accepted',
          duplicate: delivery.endsWith('duplicate'),
          accepted_version: 23,
        },
        save: installed,
      }),
    )
    vi.stubGlobal('fetch', fetch)
    try {
      await store.load('save_one')
      const scene = new Group()
      const rail = new Mesh(new BufferGeometry(), new MeshBasicMaterial())
      const effects = createStarlineEffects(scene, new Vector3(), rail, true)
      const marker = scene.getObjectByName('published-construction-marker')!
      effects.update(starlineLiveView(store.snapshot!), false, 0)
      expect(marker.visible).toBe(true)
      await store.submitSurvey('install_rail')
      if (delivery.startsWith('retry-')) {
        expect(store.pendingState).toBe('unknown')
        await store.retry()
        expect(fetch.mock.calls[1]![1].body).toBe(fetch.mock.calls[2]![1].body)
      }
      expect(store.pendingState).toBe('accepted')
      expect(store.snapshot).toMatchObject({ scene_id: 'boarding', version: 23 })
      const view = starlineLiveView(store.snapshot!)!
      expect(view.phase).toBe('installed')
      expect(view.fresh).toBe(delivery === 'first')
      effects.update(view, true, 10)
      expect(effects.frame(10, true)).toBe(delivery === 'first' ? 'installed' : undefined)
      expect(marker.visible).toBe(false)
      expect(effects.frame(1000, true)).toBeUndefined()
      effects.update(view, true, 1010)
      expect(effects.frame(1010, true)).toBeUndefined()
    } finally {
      disposePinia(pinia)
      vi.unstubAllGlobals()
    }
  },
)

it('only builds private transition cues from the matching role projection', () => {
  const driver: StarlineLiveView = {
    ...before,
    scope: 'driver',
    local: { role: 'b', shape: 'unreadable', samples: null, near: false, far: false },
  }
  expect(
    starlineCue(before, {
      ...before,
      version: 7,
      fresh: true,
      local: { role: 'a', baffle: 'damped', marker: null },
    }),
  ).toBe('baffle')
  const sampled: StarlineLiveView = {
    ...driver,
    version: 7,
    fresh: true,
    local: { role: 'b', shape: 'track_peak', samples: [2], near: true, far: false },
  }
  expect(starlineCue(driver, sampled)).toBe('near')
  expect(starlineCue(before, sampled)).toBeUndefined()
  expect(starlineCue(driver, { ...after, echoVerified: false })).toBeUndefined()
})

it('maintains static final frames, consumes duplicates and cancels effects on restore', () => {
  const rail = new Mesh(new BufferGeometry(), new MeshBasicMaterial())
  const scene = new Group()
  const view = createStarlineEffects(scene, new Vector3(), rail, true)
  const marker = scene.getObjectByName('published-construction-marker')!
  view.update(before, true, 10)
  expect(view.frame(10, true)).toBeUndefined()
  view.update(after, true, 20)
  expect(view.frame(20, true)).toBe('echo-verified')
  view.update(after, true, 100)
  expect(view.frame(821, true)).toBeUndefined()
  view.update({ ...after, version: 8, phase: 'verified' }, true, 900)
  expect(view.frame(900, true)).toBe('survey-verified')
  view.update(
    { ...after, version: 9, fresh: false, phase: 'published', segment: 'bridge_2' },
    true,
    910,
  )
  expect(view.frame(910, true)).toBeUndefined()
  expect(marker.visible).toBe(true)
  view.update({ ...after, scope: 'two' }, true, 920)
  expect(view.frame(920, true)).toBeUndefined()
  expect(marker.visible).toBe(false)
  view.update({ ...after, scope: 'two', version: 8, phase: 'verified' }, true, 925)
  expect(view.frame(925, true)).toBe('survey-verified')
  view.update({ ...after, scope: 'three' }, true, 926)
  expect(view.frame(926, true)).toBeUndefined()
  view.update(
    { ...after, scope: 'three', version: 8, phase: 'published', segment: 'bridge_2' },
    false,
    930,
  )
  expect(view.frame(931, false)).toBeUndefined()
  expect(marker.visible).toBe(true)
  expect(marker.scale.x).toBe(1)
})
