import { mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { resolve } from 'node:path'
import { BoxGeometry, Group, Mesh, MeshStandardMaterial, Texture } from 'three'
import { disposeModel, starlineView } from '../src/3d/scenes/starline'
import CutscenePreview from '../src/3d/cutscenes/CutscenePreview.vue'
import {
  chooseQuality,
  allowStationDownload,
  frameScheduler,
  pixelRatio,
  qualityProfiles,
  watchFrameBudget,
} from '../src/3d/core/quality'
import { parseGame } from '../src/types/game'
import { game } from './game-fixture'
import { inspectStationGlb, rejectPrivateMetadata } from './starline-glb-audit'

it.each([60, 75, 90, 120, 144])('keeps 60/30 FPS without downgrading on a %i Hz RAF', (hz) => {
  for (const tier of ['pc-high', 'pc-standard', 'mobile-standard', 'mobile-low'] as const) {
    const { frameMs } = qualityProfiles[tier]
    const schedule = frameScheduler()
    const budget = watchFrameBudget(tier)
    let draws = 0
    const duration = 120
    for (let i = 0; i < hz * duration; i++) {
      const time = Math.round((374.2 + (i * 1000) / hz) * 10) / 10
      budget.observeRefresh(time)
      if (schedule.due(time, frameMs)) {
        draws++
        budget.sample(time)
      }
    }
    expect(Math.abs(draws - (duration * 1000) / frameMs)).toBeLessThanOrEqual(1)
    expect(budget.tier).toBe(tier)
  }
})

it('drops missed deadlines, handles clock discontinuities, and resets for a changed tier', () => {
  const schedule = frameScheduler()
  const budget = watchFrameBudget('pc-high')
  const frameMs = qualityProfiles['pc-high'].frameMs
  expect(schedule.due(100, frameMs)).toBe(true)
  expect(schedule.due(104, frameMs)).toBe(false)
  const suspendedTime = 6 * 60 * 60 * 1000
  expect(schedule.due(suspendedTime, frameMs)).toBe(true)
  expect(schedule.due(suspendedTime + 1, frameMs)).toBe(false)
  expect(schedule.due(10, frameMs)).toBe(true)
  expect(schedule.due(11, frameMs)).toBe(false)
  schedule.reset()
  const mobileMs = qualityProfiles['mobile-low'].frameMs
  expect(schedule.due(11, mobileMs)).toBe(true)
  expect(schedule.due(35, mobileMs)).toBe(false)
  expect(schedule.due(45, mobileMs)).toBe(true)
  for (let time = 0; time <= 5100; time += 50) budget.sample(time)
  expect(budget.sample(suspendedTime)).toBe('pc-high')
  for (let time = suspendedTime + 50; time <= suspendedTime + 5100; time += 50) budget.sample(time)
  expect(budget.tier).toBe('pc-high')
})

// These fingerprints approve the reviewed public bytes, independently of the export manifest.
// A new export requires reviewing the scene, pixels and metadata before changing this list.
it.each([
  ['a', 'de80cfb6880b8e71e65dcfbaaf378c4a29441be83055e0b926ad08405656cc13'],
  ['b', '66d36abcf6c00a73e42f0a0784e037207bba6d72fbb4b5f6fe950655e97f7290'],
])('checks public GLB %s metadata, reviewed bytes and low-power budgets', (role, reviewedHash) => {
  const bytes = readFileSync(resolve('src/3d/assets/starline', `survey_${role}.glb`))
  const { triangles, textureBytes } = inspectStationGlb(bytes)
  expect(triangles).toBeGreaterThan(0)
  expect(triangles).toBeLessThanOrEqual(30_000)
  expect(textureBytes).toBeGreaterThan(0)
  expect(textureBytes).toBeLessThanOrEqual(24 * 1024 ** 2)
  expect(createHash('sha256').update(bytes).digest('hex')).toBe(reviewedHash)
})

it('rejects hidden JSON channels anywhere, including inside arrays', () => {
  expect(() => rejectPrivateMetadata({ nodes: [{ extras: { note: 'fixture' } }] })).toThrow(
    'extras',
  )
  expect(() => rejectPrivateMetadata({ animations: [{ name: 'fixture' }] })).toThrow('animations')
  expect(() => rejectPrivateMetadata({ images: [{ uri: 'fixture.png' }] })).toThrow('uri')
})

it('keeps the original sources and verifies every tracked R1 asset', () => {
  const project = resolve('..')
  const manifest = JSON.parse(
    readFileSync(resolve(project, 'art-src/starline/1.2.0/survey/manifest.json'), 'utf8'),
  )
  expect(manifest.revision).toBe('v002')
  expect(manifest.assets.map((asset: { file: string }) => asset.file)).toEqual(
    expect.arrayContaining(
      ['a', 'b'].flatMap((role) =>
        ['v001', 'v002'].map(
          (version) =>
            `art-src/starline/1.2.0/survey/${role}/starline_survey_${role}_${version}.blend`,
        ),
      ),
    ),
  )
  for (const asset of manifest.assets) {
    const bytes = readFileSync(resolve(project, asset.file))
    expect(bytes.length, asset.file).toBe(asset.bytes)
    expect(createHash('sha256').update(bytes).digest('hex'), asset.file).toBe(asset.sha256)
  }
})

it('limits pixel allocation independently of phone DPR and viewport', () => {
  expect(chooseQuality(390, 4)).toBe('mobile-low')
  expect(chooseQuality(390, 8)).toBe('mobile-standard')
  expect(chooseQuality(1280, 4)).toBe('pc-standard')
  expect(chooseQuality(1280, 8)).toBe('pc-high')
  expect(chooseQuality(1280, 8, undefined, { effectiveType: '3g' })).toBe('mobile-low')
  expect(chooseQuality(390, 8, undefined, { memory: 2 })).toBe('mobile-low')
  expect(allowStationDownload({ effectiveType: '2g' })).toBe(false)
  expect(allowStationDownload({ effectiveType: '4g', saveData: true })).toBe(false)
  expect(allowStationDownload({ effectiveType: '3g' })).toBe(true)
  const profile = qualityProfiles['mobile-low']
  expect(pixelRatio(profile, 390, 500, 3) ** 2 * 390 * 500).toBeCloseTo(profile.pixels)
})

it('uses two slow windows per downgrade, resets on suspension and then holds static', () => {
  const budget = watchFrameBudget('pc-high')
  for (let t = 0; t <= 5100; t += 70) budget.sample(t)
  expect(budget.tier).toBe('pc-high')
  budget.reset()
  for (let t = 6000; t <= 11000; t += 70) budget.sample(t)
  expect(budget.tier).toBe('pc-high')
  for (let t = 11040; t <= 16500; t += 70) budget.sample(t)
  expect(budget.tier).toBe('pc-standard')
  for (let t = 16510; t <= 40200; t += 75) budget.sample(t)
  expect(budget.tier).toBe('static')
  budget.reset()
  expect(budget.sample(50000)).toBe('static')
})

it('downgrades sustained p95 misses that fit the average budget, with two-window hysteresis', () => {
  const budget = watchFrameBudget('pc-high')
  const draw = (time: number) => {
    // At 120 Hz these are missed draw deadlines, not regular 75 Hz quantization.
    budget.observeRefresh(time - 1000 / 120)
    budget.observeRefresh(time)
    return budget.sample(time)
  }
  let refreshes = 0
  for (let frame = 1; frame <= 420; frame++) {
    refreshes += frame % 10 === 0 ? 4 : 2
    draw((refreshes * 1000) / 120)
    if (frame === 280) expect(budget.tier).toBe('pc-high')
  }
  expect(budget.tier).toBe('pc-high')
  for (let frame = 421; frame <= 620; frame++) {
    refreshes += frame % 10 === 0 ? 4 : 2
    draw((refreshes * 1000) / 120)
  }
  expect(budget.tier).toBe('pc-standard')
})

it('probes the previous tier once after four healthy windows and stops repeating a failed promotion', () => {
  const budget = watchFrameBudget('pc-high')
  let time = 0
  const drive = (elapsed: number, frameMs: number, cpu: number) => {
    const end = time + elapsed
    while (time < end) {
      time += frameMs
      budget.observeRefresh(time)
      budget.sample(time, cpu)
    }
  }
  drive(10_100, 30, 19)
  expect(budget.tier).toBe('pc-standard')
  drive(15_100, 1000 / 60, 3)
  expect(budget.tier).toBe('pc-standard')
  drive(5_050, 1000 / 60, 3)
  expect(budget.tier).toBe('pc-high')
  drive(10_100, 30, 19)
  expect(budget.tier).toBe('pc-standard')
  drive(60_000, 1000 / 60, 3)
  expect(budget.tier).toBe('pc-standard')
})

it('ignores an isolated long frame and keeps the initial tier as the recovery ceiling', () => {
  const budget = watchFrameBudget('mobile-standard')
  let time = 0
  for (let frame = 0; frame < 1200; frame++) {
    time += frame === 200 ? 400 : 1000 / 30
    budget.observeRefresh(time)
    budget.sample(time, 3)
  }
  expect(budget.tier).toBe('mobile-standard')
})

it('does not probe a 60 FPS tier while RAF stays limited to 30 Hz', () => {
  const budget = watchFrameBudget('pc-standard')
  for (let frame = 0; frame < 2400; frame++) {
    const time = (frame * 1000) / 30
    budget.observeRefresh(time)
    budget.sample(time, 1)
  }
  expect(budget.tier).toBe('mobile-low')
})

it('maps only the confirmed effects visible from each station', () => {
  const source = parseGame({ ...game(), script_id: 'starline', scene_id: 'survey' })
  source.presentation.visual_state = [
    { id: 'gate_position', value: 'east' },
    { id: 'echo_available', value: true },
    { id: 'rail_connected', value: true },
  ]
  source.personal.devices = { echo_gate: {} }
  expect(starlineView(source)).toMatchObject({
    platform: true,
    gate: 'east',
    echo: false,
    hotspots: ['echo_gate'],
  })
  expect(starlineView({ ...source, role: 'b', scene_id: 'boarding' })).toEqual({
    platform: false,
    stage: 'boarding',
    gate: undefined,
    echo: true,
    connected: true,
    hotspots: [],
  })
  expect(starlineView({ ...source, script_id: 'lighthouse' })).toBeNull()
})
it.each(['ended', 'skipped'] as const)('finishes a local preview once on %s', async (reason) => {
  const play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue()
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {})
  const w = mount(CutscenePreview, { props: { src: '/local-test.webm' } })
  expect(play).not.toHaveBeenCalled()
  await w.get('button').trigger('click')
  expect(play).toHaveBeenCalledOnce()
  if (reason === 'skipped') await w.get('button').trigger('click')
  await w.get('video').trigger('ended')
  expect(w.emitted('finished')).toEqual([[reason]])
  w.unmount()
})

it.each([
  ['a', 'echo_gate', 'power_panel'],
  ['b', 'power_panel', 'echo_gate'],
])('ships a self-contained GLB for role %s with an owned device anchor', (role, owned, partner) => {
  const bytes = readFileSync(resolve('src/3d/assets/starline', `survey_${role}.glb`))
  expect(bytes.toString('ascii', 0, 4)).toBe('glTF')
  expect(bytes.readUInt32LE(4)).toBe(2)
  expect(bytes.readUInt32LE(8)).toBe(bytes.length)
  const gltf = JSON.parse(bytes.toString('utf8', 20, 20 + bytes.readUInt32LE(12)))
  const nodes: { name: string; children?: number[] }[] = gltf.nodes
  const children = (name: string) =>
    nodes.find((n) => n.name === name)?.children?.map((i) => nodes[i]?.name)
  expect(children(`starline_${role}`)).toEqual(
    expect.arrayContaining(['env', 'devices', 'anchors', 'lights_ref']),
  )
  expect(children('devices')).toContain(owned)
  const devices = role === 'a' ? ['echo_gate', 'platform'] : ['power_panel']
  expect(children('devices')?.sort()).toEqual(devices)
  expect(children('anchors')?.sort()).toEqual(devices.map((id) => 'anchor_' + id))
  expect(nodes.some((n) => n.name.includes(partner))).toBe(false)
  expect(gltf.buffers).toHaveLength(1)
  expect(gltf.buffers[0]).not.toHaveProperty('uri')
  expect(gltf.images).toHaveLength(2)
  for (const image of gltf.images) {
    expect(image.mimeType).toBe('image/png')
    expect(image).not.toHaveProperty('uri')
    const chunk = gltf.bufferViews[image.bufferView]
    const offset = 28 + bytes.readUInt32LE(12) + (chunk.byteOffset ?? 0)
    expect(bytes.toString('ascii', offset + 1, offset + 4)).toBe('PNG')
    expect(chunk.byteLength).toBeGreaterThan(0)
  }
})

it('releases shared geometry, materials, textures and decoded pixels once on unload', () => {
  const root = new Group()
  const geometry = new BoxGeometry()
  const image = { close: vi.fn() }
  const texture = new Texture()
  texture.image = image
  const material = new MeshStandardMaterial({ map: texture, emissiveMap: texture })
  root.add(new Mesh(geometry, material), new Mesh(geometry, material))
  const disposers = [geometry, material, texture].map((resource) => vi.spyOn(resource, 'dispose'))
  disposeModel(root)
  for (const dispose of disposers) expect(dispose).toHaveBeenCalledOnce()
  expect(image.close).toHaveBeenCalledOnce()
})
