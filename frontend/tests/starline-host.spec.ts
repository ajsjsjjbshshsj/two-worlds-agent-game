import { Color, Group, Vector3 } from 'three'
import { afterEach, expect, it, vi } from 'vitest'
import { mountStation } from '../src/3d/core/host'

const renderer = vi.hoisted(() => ({
  info: { render: { calls: 4, triangles: 200 } },
  render: vi.fn(),
  setAnimationLoop: vi.fn<(tick: ((time: number) => void) | null) => void>(),
  setDrawingBufferSize: vi.fn(),
  dispose: vi.fn(),
  forceContextLoss: vi.fn(),
}))
vi.mock('three', async (importOriginal) => ({
  ...(await importOriginal<typeof import('three')>()),
  WebGLRenderer: vi.fn(function () {
    return renderer
  }),
}))

function fixture(platform: boolean) {
  const canvas = document.createElement('canvas')
  Object.defineProperties(canvas, { clientWidth: { value: 390 }, clientHeight: { value: 450 } })
  const media = Object.assign(new EventTarget(), { matches: false })
  vi.stubGlobal('matchMedia', () => media)
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      disconnect() {}
    },
  )
  const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
  const station = {
    platform,
    root: new Group(),
    sky: new Color(0x243a52),
    anchors: [
      { id: platform ? ('echo_gate' as const) : ('power_panel' as const), position: new Vector3() },
    ],
    eye: new Vector3(0, 0, 3),
    target: new Vector3(),
    lightingOrigin: new Vector3(),
    effects: null,
    update: vi.fn(),
    dispose: vi.fn(),
  }
  const place = vi.fn()
  const loss = vi.fn()
  const host = mountStation(canvas, station, place, loss, () => true)
  return { canvas, hidden, host, loss, media, place, station }
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.clearAllMocks()
  vi.unstubAllGlobals()
})

it.each([true, false])(
  'pauses and resumes either role without recreating resources (%s)',
  (platform) => {
    const { canvas, hidden, host, media, station } = fixture(platform)
    const before = renderer.render.mock.calls.length
    const original = renderer.setAnimationLoop.mock.lastCall?.[0]
    hidden.mockReturnValue(true)
    document.dispatchEvent(new Event('visibilitychange'))
    expect(renderer.setAnimationLoop).toHaveBeenLastCalledWith(null)
    original?.(5000)
    host.update({
      platform,
      stage: 'boarding',
      gate: undefined,
      echo: true,
      connected: true,
      hotspots: [],
    })
    expect(renderer.render).toHaveBeenCalledTimes(before)
    expect(station.update).toHaveBeenCalledOnce()
    hidden.mockReturnValue(false)
    document.dispatchEvent(new Event('visibilitychange'))
    expect(renderer.setAnimationLoop).toHaveBeenLastCalledWith(expect.any(Function))
    expect(renderer.render).toHaveBeenCalledTimes(before + 1)
    expect(renderer.setDrawingBufferSize).toHaveBeenCalledOnce()
    expect(station.dispose).not.toHaveBeenCalled()
    media.matches = true
    media.dispatchEvent(new Event('change'))
    expect(renderer.setAnimationLoop).toHaveBeenLastCalledWith(null)
    expect(canvas.dataset.drawCalls).toBe('4')
    host.dispose()
  },
)

it('disposes only once, removes the context listener, and ignores a late frame', () => {
  const { canvas, host, loss, station } = fixture(true)
  const tick = renderer.setAnimationLoop.mock.lastCall?.[0]
  canvas.dispatchEvent(new Event('webglcontextlost'))
  expect(loss).toHaveBeenCalledOnce()
  host.dispose()
  host.dispose()
  canvas.dispatchEvent(new Event('webglcontextlost'))
  const count = renderer.render.mock.calls.length
  tick?.(50)
  expect(loss).toHaveBeenCalledOnce()
  expect(renderer.render).toHaveBeenCalledTimes(count)
  expect(station.dispose).toHaveBeenCalledOnce()
  expect(renderer.dispose).toHaveBeenCalledOnce()
  expect(renderer.forceContextLoss).toHaveBeenCalledOnce()
})
