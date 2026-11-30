import {
  DirectionalLight,
  FogExp2,
  HemisphereLight,
  PerspectiveCamera,
  PointLight,
  Scene,
  WebGLRenderer,
} from 'three'
import type { loadStation, StationDevice, StationView } from '../scenes/starline'

export function mountStation(
  canvas: HTMLCanvasElement,
  station: Awaited<ReturnType<typeof loadStation>>,
  place: (id: StationDevice, x: number, y: number) => void,
  lost: () => void,
) {
  const renderer = new WebGLRenderer({ canvas, antialias: true, powerPreference: 'low-power' })
  let pixelRatio = Math.min(window.devicePixelRatio || 1, canvas.clientWidth < 550 ? 1 : 1.5)
  renderer.setPixelRatio(pixelRatio)
  const scene = new Scene()
  scene.background = station.sky
  scene.fog = new FogExp2(station.sky, 0.034)
  const key = new DirectionalLight(0xffdfb3, 1.9)
  key.position.set(-4, 8, 3)
  const practical = new PointLight(
    station.platform ? 0xffb86c : 0x79e4dc,
    station.platform ? 30 : 5,
    12,
  )
  practical.position.copy(station.lightingOrigin).addScalar(0.85)
  scene.add(station.root, key, practical, new HemisphereLight(0xc7e3ff, 0x65596b, 0.9))
  const distantFittings = station.root.getObjectByName('distant_fittings')
  const camera = new PerspectiveCamera(48, 1, 0.1, 80)
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
  const point = station.lightingOrigin.clone()
  const lookAt = station.target.clone()
  let frames = 0
  let windowStart = 0
  function draw(time: number) {
    if (document.hidden) return
    // Bound fill cost on software and low-power GPUs; never oscillate up.
    if (time > 0 && !reduced.matches) {
      if (!windowStart) windowStart = time
      frames++
      if (time - windowStart >= 2000) {
        if ((time - windowStart) / frames > 36) {
          if (pixelRatio > 0.6) {
            pixelRatio = Math.max(0.6, pixelRatio * 0.75)
            renderer.setPixelRatio(pixelRatio)
          } else if (practical.parent) {
            scene.remove(practical)
            if (distantFittings) distantFittings.visible = false
          }
        }
        windowStart = time
        frames = 0
      }
    }
    camera.position.copy(station.eye)
    lookAt.copy(station.target)
    // Keep the left instrument and its complete touch label inside a portrait crop.
    if (!station.platform && camera.aspect < 1) {
      camera.position.x -= 0.38
      lookAt.x -= 0.38
    }
    if (!reduced.matches) camera.position.x += Math.sin(time / 7000) * 0.035
    camera.lookAt(lookAt)
    renderer.render(scene, camera)
    for (const { id, position } of station.anchors) {
      point.copy(position).project(camera)
      place(id, (1 + point.x) * 50, (1 - point.y) * 50)
    }
  }
  function resize() {
    const { clientWidth: w, clientHeight: h } = canvas
    if (!w || !h) return
    camera.aspect = w / h
    camera.updateProjectionMatrix()
    renderer.setSize(w, h, false)
    draw(0)
  }
  function animate() {
    windowStart = frames = 0
    renderer.setAnimationLoop(document.hidden || reduced.matches ? null : draw)
    if (!document.hidden) draw(0)
  }
  const observer = new ResizeObserver(resize)
  observer.observe(canvas)
  canvas.addEventListener('webglcontextlost', lost)
  document.addEventListener('visibilitychange', animate)
  reduced.addEventListener('change', animate)
  resize()
  animate()
  return {
    update(view: StationView) {
      station.update(view)
      draw(0)
    },
    dispose() {
      renderer.setAnimationLoop(null)
      observer.disconnect()
      canvas.removeEventListener('webglcontextlost', lost)
      document.removeEventListener('visibilitychange', animate)
      reduced.removeEventListener('change', animate)
      station.dispose()
      renderer.dispose()
      renderer.forceContextLoss()
    },
  }
}
