import {
  ACESFilmicToneMapping,
  Color,
  DirectionalLight,
  FogExp2,
  HemisphereLight,
  PerspectiveCamera,
  Scene,
  WebGLRenderer,
} from 'three'
import type { loadStation, StationDevice, StationView } from '../scenes/starline'
import {
  chooseQuality,
  frameScheduler,
  pixelRatio,
  qualityProfiles,
  watchFrameBudget,
  type SceneNavigator,
} from './quality'

export function mountStation(
  canvas: HTMLCanvasElement,
  station: Awaited<ReturnType<typeof loadStation>>,
  place: (id: StationDevice, x: number, y: number) => void,
  lost: () => void,
  connected: () => boolean,
) {
  const requested = new URLSearchParams(location.search).get('quality') ?? undefined
  const device = navigator as SceneNavigator
  const budget = watchFrameBudget(
    chooseQuality(canvas.clientWidth, navigator.hardwareConcurrency, requested, {
      memory: device.deviceMemory,
      effectiveType: device.connection?.effectiveType,
    }),
  )
  let profile = qualityProfiles[budget.tier === 'static' ? 'mobile-low' : budget.tier]
  const renderer = new WebGLRenderer({ canvas, antialias: false, powerPreference: 'low-power' })
  renderer.toneMapping = ACESFilmicToneMapping
  renderer.toneMappingExposure = station.platform ? 1.04 : 1.12
  const scene = new Scene()
  scene.background = station.sky
  const fog = new FogExp2(station.sky, station.platform ? 0.043 : 0.058)
  scene.fog = fog
  const key = new DirectionalLight(new Color(station.platform ? 0xffd0a0 : 0xb0e7ff), 2.35)
  key.position.set(station.platform ? 3 : -4, 5, 2)
  const ambient = station.platform
    ? new HemisphereLight(0xe2d0bc, 0x667f9e, 1.05)
    : new HemisphereLight(0xb0c9f1, 0x4d556b, 0.95)
  scene.add(station.root, key, ambient)
  const distantFittings = station.root.getObjectByName('distant_fittings')
  const camera = new PerspectiveCamera(48, 1, 0.1, 80)
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
  const point = station.lightingOrigin.clone()
  const lookAt = station.target.clone()
  const schedule = frameScheduler()
  const motionAllowed = () => !document.hidden && !reduced.matches && budget.tier !== 'static'
  function draw(time: number) {
    if (document.hidden) return
    fog.color.copy(station.sky)
    const cue = station.effects?.frame(time || performance.now(), motionAllowed() && connected())
    if (cue) {
      if (canvas.dataset.cue !== cue) canvas.dataset.cue = cue
    } else if (canvas.dataset.cue) {
      delete canvas.dataset.cue
    }
    key.intensity = 2.35 + (time && !reduced.matches ? Math.sin(time / 970) * profile.flicker : 0)
    camera.position.copy(station.eye)
    lookAt.copy(station.target)
    if (!station.platform && camera.aspect < 1) {
      camera.position.x -= 0.23
      lookAt.x -= 0.35
    } else if (station.platform && camera.aspect < 1) {
      lookAt.x -= 0.2
    }
    if (time && profile.detail && !reduced.matches)
      camera.position.x += Math.sin(time / 7000) * 0.018
    camera.lookAt(lookAt)
    renderer.render(scene, camera)
    const { calls, triangles } = renderer.info.render
    if (canvas.dataset.drawCalls !== String(calls)) canvas.dataset.drawCalls = String(calls)
    if (canvas.dataset.triangles !== String(triangles)) canvas.dataset.triangles = String(triangles)
    for (const { id, position } of station.anchors) {
      point.copy(position).project(camera)
      place(id, (1 + point.x) * 50, (1 - point.y) * 50)
    }
  }
  function tick(time: number) {
    if (document.hidden || reduced.matches || !schedule.due(time, profile.frameMs)) return
    const before = budget.tier
    if (budget.sample(time) !== before) {
      resize()
      animate()
    } else {
      draw(time)
    }
  }
  function resize() {
    const { clientWidth: w, clientHeight: h } = canvas
    if (!w || !h) return
    profile = qualityProfiles[budget.tier === 'static' ? 'mobile-low' : budget.tier]
    canvas.dataset.quality = budget.tier
    if (distantFittings) distantFittings.visible = profile.detail
    renderer.setPixelRatio(pixelRatio(profile, w, h, window.devicePixelRatio || 1))
    camera.aspect = w / h
    camera.fov = w < h ? (station.platform ? 54 : 58) : 48
    camera.updateProjectionMatrix()
    renderer.setSize(w, h, false)
    draw(0)
  }
  function animate() {
    budget.reset()
    schedule.reset()
    renderer.setAnimationLoop(
      document.hidden || reduced.matches || budget.tier === 'static' ? null : tick,
    )
  }
  function refreshMotion() {
    station.effects?.cancel()
    animate()
    draw(0)
  }
  const observer = new ResizeObserver(resize)
  observer.observe(canvas)
  canvas.addEventListener('webglcontextlost', lost)
  document.addEventListener('visibilitychange', refreshMotion)
  reduced.addEventListener('change', refreshMotion)
  resize()
  animate()
  return {
    update(view: StationView) {
      station.update(view, motionAllowed() && connected(), performance.now())
      draw(0)
    },
    cancelPerformance() {
      station.effects?.cancel()
      draw(0)
    },
    dispose() {
      renderer.setAnimationLoop(null)
      observer.disconnect()
      canvas.removeEventListener('webglcontextlost', lost)
      document.removeEventListener('visibilitychange', refreshMotion)
      reduced.removeEventListener('change', refreshMotion)
      station.dispose()
      renderer.dispose()
      renderer.forceContextLoss()
    },
  }
}
