import { BoxGeometry, Color, Group, Mesh, MeshStandardMaterial, Vector3 } from 'three'
import type { GameSnapshot } from '../../types/game'

export function starlineView(
  snapshot: Pick<GameSnapshot, 'script_id' | 'role' | 'scene_id' | 'presentation' | 'personal'>,
) {
  if (snapshot.script_id !== 'starline') return null
  const platform = snapshot.role === 'a'
  const values = new Map(snapshot.presentation.visual_state?.map(({ id, value }) => [id, value]))
  const device = platform ? 'echo_gate' : 'power_panel'
  return {
    platform,
    stage: snapshot.scene_id,
    gate: platform ? values.get('gate_position') : undefined,
    echo: !platform && values.get('echo_available') === true,
    connected: values.get('rail_connected') === true,
    hotspot: Object.hasOwn(snapshot.personal.devices, device) ? device : null,
  }
}
export type StationView = NonNullable<ReturnType<typeof starlineView>>

// One metre per unit. Only generic architecture is shared across the two sets.
export function createStation(view: StationView) {
  const root = new Group()
  const geometry = new BoxGeometry()
  const materials = new Map<number, MeshStandardMaterial>()
  function box(x: number, y: number, z: number, w: number, h: number, d: number, color: number) {
    let material = materials.get(color)
    if (!material) {
      material = new MeshStandardMaterial({ color, roughness: 0.78, metalness: 0.22 })
      materials.set(color, material)
    }
    const mesh = new Mesh(geometry, material)
    mesh.scale.set(w, h, d)
    mesh.position.set(x, y, z)
    root.add(mesh)
    return mesh
  }
  const steel = 0x506677
  box(0, -0.5, 0, 17, 0.8, 26, 0x1e2b37)
  for (const x of [-1, 1]) {
    box(x, 0.12, -7, 0.09, 0.12, 10, steel)
    box(x, 0.12, 4, 0.09, 0.12, 8, steel)
  }
  // Receding portal frames keep the rail corridor legible through the cab window.
  for (const z of [-6, -10, -14]) {
    for (const x of [-2.7, 2.7]) {
      box(x, 1.8, z, 0.24, 3.6, 0.3, steel)
      box(x, 2.8, z + 0.2, 0.18, 0.5, 0.12, 0xe8bd80)
    }
    box(0, 3.7, z, 5.6, 0.3, 0.3, steel)
  }
  for (let z = -11; z < 9; z += 1) box(0, 0, z, 2.7, 0.12, 0.22, 0x564846)
  const bridge = box(0, 0.23, -1, 2.5, 0.18, 2, 0xc2a267)
  if (view.platform) {
    box(-1.9, 0.64, 1, 0.3, 1.28, 0.3, steel)
    box(-3, 0.4, 0, 3.2, 0.8, 19, 0x645c55)
    for (let z = -8; z <= 4; z += 4) {
      box(-3, 2.4, z, 0.18, 4, 0.18, steel)
      box(-2.7, 4.35, z, 1.2, 0.12, 0.38, 0xf4c27d)
    }
    box(-3, 4.6, -2, 3.6, 0.2, 15, 0x384454)
  } else {
    box(0, 0.72, 3.6, 5, 1.35, 1.6, 0x394951)
    for (const x of [-1.6, -1.3, -1, 1, 1.3, 1.6]) {
      box(x, 1.44, 3.8, 0.14, 0.13, 0.3, 0xc0ad90)
    }
    for (const x of [-2.6, 2.6]) box(x, 2.5, 3, 0.24, 5, 1.4, steel)
    box(0, 4.8, 3, 5.4, 0.28, 1.4, steel)
  }
  const device = view.platform
    ? box(-1.9, 1.25, 1, 1.8, 0.22, 0.22, 0xeb9a56)
    : box(0, 1.52, 3.6, 1.6, 0.48, 0.5, 0x52aca7)
  function update(next: StationView) {
    device.rotation.y = next.gate === 'east' ? 0.9 : next.gate === 'west' ? -0.9 : 0
    device.material.emissive.setHex(next.echo ? 0x18766d : 0)
    bridge.visible = next.connected
  }
  update(view)
  return {
    root,
    update,
    anchor: device.position.clone().add(new Vector3(0, 0.45, 0)),
    sky: new Color(view.stage === 'survey' ? 0x1c3043 : 0x53434d),
    eye: view.platform ? new Vector3(5.6, 4.7, 7.5) : new Vector3(0.35, 3.25, 8.4),
    target: view.platform ? new Vector3(-1.1, 1.4, -1) : new Vector3(0, 1.5, 0),
    dispose() {
      geometry.dispose()
      for (const material of materials.values()) material.dispose()
    },
  }
}
