import {
  DirectionalLight,
  FogExp2,
  HemisphereLight,
  PerspectiveCamera,
  Scene,
  WebGLRenderer,
} from 'three'
import { createStation, type StationView } from '../scenes/starline'

export function mountStation(
  canvas: HTMLCanvasElement,
  initial: StationView,
  place: (x: number, y: number) => void,
  lost: () => void,
) {
  const renderer = new WebGLRenderer({ canvas, antialias: true, powerPreference: 'low-power' })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5))
  const station = createStation(initial)
  const scene = new Scene()
  scene.background = station.sky
  scene.fog = new FogExp2(station.sky, 0.045)
  const key = new DirectionalLight(0xffdfa8, 2.8)
  key.position.set(-4, 8, 3)
  scene.add(station.root, key, new HemisphereLight(0xd6edff, 0xa48771, 2))
  const camera = new PerspectiveCamera(48, 1, 0.1, 80)
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
  const point = station.anchor.clone()
  function draw(time: number) {
    camera.position.copy(station.eye)
    if (!reduced.matches) camera.position.x += Math.sin(time / 7000) * 0.035
    camera.lookAt(station.target)
    renderer.render(scene, camera)
    point.copy(station.anchor).project(camera)
    place((1 + point.x) * 50, (1 - point.y) * 50)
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
