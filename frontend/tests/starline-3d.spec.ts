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
  pixelRatio,
  qualityProfiles,
  watchFrameBudget,
} from '../src/3d/core/quality'
import { parseGame } from '../src/types/game'
import { game } from './game-fixture'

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
