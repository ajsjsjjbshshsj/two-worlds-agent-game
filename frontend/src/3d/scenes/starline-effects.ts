import {
  Box3,
  BoxGeometry,
  BufferAttribute,
  BufferGeometry,
  Group,
  LineSegments,
  LineBasicMaterial,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  RingGeometry,
  Vector3,
} from 'three'
import { starlineCue, type StarlineCue, type StarlineLiveView } from './starline-live'

const tone = { idle: 0x67919f, ready: 0x72f1db, verified: 0x94ffae, published: 0xffcb69 }
const duration = 800

export function createStarlineEffects(
  root: Object3D,
  origin: Vector3,
  rail: Object3D,
  platform: boolean,
) {
  const group = new Group()
  root.add(group)
  const relay = new Mesh(new RingGeometry(0.05, 0.11, 20), new MeshBasicMaterial())
  relay.position.copy(origin).add(new Vector3(platform ? 0.2 : 1.15, 0.6, 0.24))
  const site = new Mesh(
    new RingGeometry(0.32, 0.45, 24),
    new MeshBasicMaterial({ color: tone.published }),
  )
  site.name = 'published-construction-marker'
  new Box3().setFromObject(rail).getCenter(site.position)
  site.position.y += 0.12
  site.rotation.x = -Math.PI / 2
  group.add(relay, site)

  const baffle = platform
    ? new Mesh(new BoxGeometry(0.34, 0.21, 0.035), new MeshBasicMaterial({ color: 0xf7bd6c }))
    : undefined
  const reference = platform
    ? new Mesh(new RingGeometry(0.035, 0.075, 16), new MeshBasicMaterial({ color: 0xa4e8ff }))
    : undefined
  const screen = platform
    ? undefined
    : new LineSegments(new BufferGeometry(), new LineBasicMaterial({ color: tone.ready }))
  const points = screen ? new BufferAttribute(new Float32Array(24 * 3), 3) : undefined
  if (baffle && reference) {
    baffle.position.copy(origin).add(new Vector3(-0.51, 0.35, 0.24))
    reference.position.copy(baffle.position).add(new Vector3(0, 0.31, 0.02))
    group.add(baffle, reference)
  }
  if (screen && points) {
    screen.position.copy(origin).add(new Vector3(0.18, 0.79, 0.1))
    screen.geometry.setAttribute('position', points)
    screen.frustumCulled = false
    group.add(screen)
  }

  let previous: StarlineLiveView | null = null
  let cue: { id: StarlineCue; at: number } | undefined
  let scaled = false
  function cancel() {
    cue = undefined
  }
  function update(next: StarlineLiveView | null, animate: boolean, at: number) {
    // Ignore duplicate deliveries of the same accepted version.
    if (next && previous && next.scope === previous.scope && next.version <= previous.version)
      return
    const id = animate ? starlineCue(previous, next) : undefined
    cue = id ? { id, at } : undefined
    previous = next
    group.visible = !!next
    if (!next) return
    const stock =
      next.phase === 'installed' || next.phase === 'verified'
        ? tone.verified
        : next.phase === 'published'
          ? tone.published
          : next.echoVerified
            ? tone.ready
            : tone.idle
    relay.material.color.setHex(stock)
    site.visible = next.phase === 'published' && next.segment !== null
    if (next.local.role === 'a' && baffle && reference) {
      baffle.visible = next.scene === 'survey'
      baffle.rotation.y =
        next.local.baffle === 'damped' ? 0.15 : next.local.baffle === 'crosswise' ? 1.2 : -0.8
      reference.visible = next.scene === 'survey' && next.local.marker !== null
      reference.position.x = baffle.position.x + (next.local.marker ?? 0) * 0.12
    }
    if (next.local.role === 'b' && screen && points) {
      const { samples, near, far, shape } = next.local
      screen.visible = next.scene === 'survey'
      screen.material.color.setHex(shape === 'unreadable' ? tone.idle : tone.ready)
      let index = 0
      const point = (x: number, y: number) => points.setXYZ(index++, x, y, 0)
      for (let i = 0; i < 8; i++) {
        point(-0.4 + i * 0.1, (samples?.[i] ?? 0) / 410)
        point(-0.3 + i * 0.1, (samples?.[i + 1] ?? 0) / 410)
      }
      // Two independent tick marks encode only whether a sample was accepted.
      if (near) {
        point(-0.28, -0.055)
        point(-0.06, -0.055)
      }
      if (far) {
        point(0.06, -0.055)
        point(0.28, -0.055)
      }
      points.needsUpdate = true
      screen.geometry.setDrawRange(0, index)
    }
  }

  function frame(now: number, animate: boolean) {
    if (!animate || (cue && now - cue.at >= duration)) cancel()
    if (!cue && !scaled) return
    scaled = cue !== undefined
    const pulse = cue ? 1 + 0.44 * Math.sin((Math.PI * Math.max(0, now - cue.at)) / duration) : 1
    relay.scale.setScalar(pulse)
    baffle?.scale.setScalar(cue?.id === 'baffle' ? pulse : 1)
    reference?.scale.setScalar(cue?.id === 'reference' ? pulse : 1)
    screen?.scale.setScalar(
      cue && ['sonar', 'batch', 'near', 'far', 'echo-verified'].includes(cue.id) ? pulse : 1,
    )
    site.scale.setScalar(cue?.id === 'published' ? pulse : 1)
    return cue?.id
  }

  return { update, frame, cancel }
}
