import { BufferGeometry, Group, Mesh, MeshBasicMaterial, Vector3 } from 'three'
import { expect, it } from 'vitest'
import { createStarlineEffects } from '../src/3d/scenes/starline-effects'
import {
  starlineCue,
  starlineLiveView,
  type StarlineLiveView,
} from '../src/3d/scenes/starline-live'
import { parseGame, type GameSnapshot } from '../src/types/game'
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
