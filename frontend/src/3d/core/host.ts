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
  scene.matrixAutoUpdate = false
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
  const positions = new Map<StationDevice, [number, number]>()
  let dimensions: [number, number, number] | undefined
  let disposed = false
  const motionAllowed = () =>
    !disposed && !document.hidden && !reduced.matches && budget.tier !== 'static'
  function updateCamera(time: number) {
    camera.position.copy(station.eye)
    lookAt.copy(station.target)
    if (camera.aspect < 1) {
      if (!station.platform) camera.position.x -= 0.23
      lookAt.x -= station.platform ? 0.2 : 0.35
    }
    if (time) camera.position.x += Math.sin(time / 7000) * 0.018
    camera.lookAt(lookAt)
  }
  function placeHotspots() {
    for (const { id, position } of station.anchors) {
      point.copy(position).project(camera)
      // Tenths of a percent maintain comfortable alignment without subpixel DOM churn.
      const x = Math.round((1 + point.x) * 500) / 10
      const y = Math.round((1 - point.y) * 500) / 10
      const previous = positions.get(id)
      if (previous?.[0] === x && previous[1] === y) continue
      positions.set(id, [x, y])
      place(id, x, y)
    }
  }
  function draw(time: number) {
    if (disposed || document.hidden) return
    const movingCamera = time !== 0 && profile.detail
    const cue = station.effects?.frame(time || performance.now(), motionAllowed() && connected())
    if (cue) {
      if (canvas.dataset.cue !== cue) canvas.dataset.cue = cue
    } else if (canvas.dataset.cue) {
      delete canvas.dataset.cue
    }
    key.intensity = 2.35 + (time && profile.flicker ? Math.sin(time / 970) * profile.flicker : 0)
    if (movingCamera || time === 0) updateCamera(movingCamera ? time : 0)
    renderer.render(scene, camera)
    const { calls, triangles } = renderer.info.render
    if (canvas.dataset.drawCalls !== String(calls)) canvas.dataset.drawCalls = String(calls)
    if (canvas.dataset.triangles !== String(triangles)) canvas.dataset.triangles = String(triangles)
    if (movingCamera || time === 0) placeHotspots()
  }
  function tick(time: number) {
    if (!motionAllowed()) return
    budget.observeRefresh(time)
    if (!schedule.due(time, profile.frameMs)) return
    const started = performance.now()
    draw(time)
    const before = budget.tier
    if (budget.sample(time, performance.now() - started) !== before) {
      resize()
      animate()
    }
  }
  function resize() {
    if (disposed) return
    const { clientWidth: w, clientHeight: h } = canvas
    if (!w || !h) return
    profile = qualityProfiles[budget.tier === 'static' ? 'mobile-low' : budget.tier]
    canvas.dataset.quality = budget.tier
    if (distantFittings) distantFittings.visible = profile.detail
    const ratio = pixelRatio(profile, w, h, window.devicePixelRatio || 1)
    if (dimensions?.[0] !== w || dimensions[1] !== h || dimensions[2] !== ratio) {
      dimensions = [w, h, ratio]
      camera.aspect = w / h
      camera.fov = w < h ? (station.platform ? 54 : 58) : 48
      camera.updateProjectionMatrix()
      renderer.setDrawingBufferSize(w, h, ratio)
    }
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
      fog.color.copy(station.sky)
      positions.clear()
      draw(0)
    },
    cancelPerformance() {
      station.effects?.cancel()
      draw(0)
    },
    dispose() {
      if (disposed) return
      disposed = true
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
