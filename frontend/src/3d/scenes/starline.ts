import { BufferGeometry, Color, Line, Material, Mesh, Object3D, Texture, Vector3 } from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import type { GameSnapshot } from '../../types/game'
import { createStarlineEffects } from './starline-effects'
import type { StarlineLiveView } from './starline-live'

// Both GLBs are public downloads. Role selection only chooses the backdrop.
// Private clues and live readings must come from the authorized game projection.
export const stationDevices = {
  echo_gate: '查看回声闸',
  platform: '查看站台道岔',
  power_panel: '查看能源面板',
} as const
export type StationDevice = keyof typeof stationDevices
const deviceKeys = (platform: boolean): StationDevice[] =>
  platform ? ['echo_gate', 'platform'] : ['power_panel']

export function starlineView(
  snapshot: Pick<GameSnapshot, 'script_id' | 'role' | 'scene_id' | 'presentation' | 'personal'>,
) {
  if (snapshot.script_id !== 'starline') return null
  const platform = snapshot.role === 'a'
  const values = new Map(snapshot.presentation.visual_state?.map(({ id, value }) => [id, value]))
  return {
    platform,
    stage: snapshot.scene_id,
    gate: platform ? values.get('gate_position') : undefined,
    echo: !platform && values.get('echo_available') === true,
    connected: values.get('rail_connected') === true,
    hotspots: deviceKeys(platform).filter((id) => Object.hasOwn(snapshot.personal.devices, id)),
  }
}
export type StationView = NonNullable<ReturnType<typeof starlineView>> & {
  live?: StarlineLiveView | null
}

export function disposeModel(root: Object3D) {
  const geometries = new Set<BufferGeometry>()
  const materials = new Set<Material>()
  const textures = new Set<Texture>()
  root.traverse((object) => {
    if (!(object instanceof Mesh || object instanceof Line)) return
    geometries.add(object.geometry)
    for (const mat of Array.isArray(object.material) ? object.material : [object.material]) {
      materials.add(mat)
      for (const value of Object.values(mat)) if (value instanceof Texture) textures.add(value)
    }
  })
  const images = new Set<ImageBitmap>()
  for (const texture of textures) {
    if (typeof texture.image?.close === 'function') images.add(texture.image)
    texture.dispose()
  }
  for (const image of images) image.close()
  for (const material of materials) material.dispose()
  for (const geometry of geometries) geometry.dispose()
}

export async function loadStation(view: StationView, signal: AbortSignal) {
  const { default: url } = await (view.platform
    ? import('../assets/starline/survey_a.glb?url')
    : import('../assets/starline/survey_b.glb?url'))
  signal.throwIfAborted()
  const response = await fetch(url, { signal })
  if (!response.ok) throw new Error('Scene download failed')
  const { scene: root } = await new GLTFLoader().parseAsync(await response.arrayBuffer(), '')
  try {
    signal.throwIfAborted()
    const key = view.platform ? 'echo_gate' : 'power_panel'
    const device = root.getObjectByName('devices')?.getObjectByName(key)
    const anchors = deviceKeys(view.platform).map((id) => {
      const anchor = root.getObjectByName('anchors')?.getObjectByName('anchor_' + id)
      if (!anchor || !root.getObjectByName('devices')?.getObjectByName(id))
        throw new Error('Missing station device')
      return { id, position: anchor.getWorldPosition(new Vector3()) }
    })
    const bridge = root.getObjectByName('rail_insert')
    if (!device || !bridge) throw new Error('Incomplete station')
    root.traverse((object) => {
      if (view.platform && object === device) return
      object.updateMatrix()
      object.matrixAutoUpdate = false
    })
    const lamp = device.getObjectByName('instrument_lamp')
    const lightingOrigin = device.getWorldPosition(new Vector3())
    const sky = new Color()
    const effects = view.live
      ? createStarlineEffects(root, lightingOrigin, bridge, view.platform)
      : null
    function update(next: StationView, animate = false, at = 0) {
      if (next.platform)
        device!.rotation.y = next.gate === 'east' ? 0.9 : next.gate === 'west' ? -0.9 : 0
      if (lamp) lamp.visible = next.echo
      bridge!.visible = next.connected
      sky.setHex(next.stage === 'survey' ? 0x263b50 : 0x53434d)
      effects?.update(next.live ?? null, animate, at)
    }
    update(view)
    return {
      platform: view.platform,
      root,
      update,
      anchors,
      lightingOrigin,
      sky,
      effects,
      eye: view.platform ? new Vector3(-2.6, 2.14, 4.7) : new Vector3(0.1, 2.12, 2.5),
      target: view.platform ? new Vector3(-0.6, 1.8, -6) : new Vector3(0, 1.54, -3.6),
      dispose: () => disposeModel(root),
    }
  } catch (error) {
    disposeModel(root)
    throw error
  }
}
