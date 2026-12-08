import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import SceneRenderer from '../src/components/game/SceneRenderer.vue'
import { allowsScenePlate, loadScenePlate } from '../src/components/game/scene-plates'
import { parseGame } from '../src/types/game'
import { game } from './game-fixture'

const held = vi.hoisted(() => ({
  enabled: false,
  resolvers: [] as Array<(plate: { src: string; alt: string; key: string } | null) => void>,
}))

vi.mock('../src/components/game/scene-plates', async () => {
  const actual = await vi.importActual<typeof import('../src/components/game/scene-plates')>(
    '../src/components/game/scene-plates',
  )
  return {
    ...actual,
    loadScenePlate: (...args: Parameters<typeof actual.loadScenePlate>) =>
      held.enabled
        ? new Promise((resolve) => {
            held.resolvers.push(resolve)
          })
        : actual.loadScenePlate(...args),
  }
})

beforeEach(() => {
  // jsdom loads an <img> only when the optional canvas package is installed.
  // A Vite asset URL then fails and dispatches error, and the component
  // removes the candidate before the assertion can see it. The removal itself
  // is covered by an explicit error event below.
  const loader = (window as unknown as { _resourceLoader?: { fetch: () => null } })._resourceLoader
  if (loader) vi.spyOn(loader, 'fetch').mockReturnValue(null)
})

afterEach(() => {
  held.enabled = false
  held.resolvers.length = 0
  vi.unstubAllEnvs()
})

async function settle(view: ReturnType<typeof mount>, selector: string, src?: string) {
  const deadline = Date.now() + 2000
  let found = view.find(selector)
  while (Date.now() < deadline) {
    found = view.find(selector)
    if (found.exists() && (src === undefined || found.attributes('src') === src)) return
    await flushPromises()
  }
  const actual = found.exists() ? found.attributes('src') : 'missing'
  throw new Error(`expected ${selector}${src ? ` ${src}` : ''}, received ${actual}`)
}

function scene(script: string, role: string, version = '1.2.0', stage?: string) {
  return parseGame({
    ...game(),
    script_id: script,
    script_version: version,
    role,
    scene_id: stage ?? (script === 'lighthouse' ? 'calibration' : 'survey'),
    presentation: { background: null, cues: [] },
  })
}

it('keeps an exact version and scene whitelist', () => {
  expect(allowsScenePlate('starline', '1.2.0', 'a', 'survey')).toBe(true)
  expect(allowsScenePlate('starline', '1.2.0', 'b', 'completed')).toBe(true)
  expect(allowsScenePlate('lighthouse', '1.2.0', 'a', 'repair')).toBe(true)
  expect(allowsScenePlate('lighthouse', '1.2.0', 'b', 'decision')).toBe(true)
  for (const version of ['1.0.0', '1.1.0', '1.2', '1.2.1', '1.10.0']) {
    expect(allowsScenePlate('starline', version, 'a', 'survey')).toBe(false)
    expect(allowsScenePlate('lighthouse', version, 'b', 'calibration')).toBe(false)
  }
  expect(allowsScenePlate('starline', '1.2.0', 'a', 'calibration')).toBe(false)
  expect(allowsScenePlate('lighthouse', '1.2.0', 'b', 'survey')).toBe(false)
  expect(allowsScenePlate('unknown', '1.2.0', 'a', 'survey')).toBe(false)
  expect(allowsScenePlate('starline', '1.2.0', 'c', 'survey')).toBe(false)
})

it('does not load a plate from the default build or a query string', async () => {
  window.history.replaceState(null, '', '/saves/save_one?candidates=1')
  expect(await loadScenePlate('starline', '1.2.0', 'a', 'survey')).toBeNull()
  const view = mount(SceneRenderer, {
    props: { snapshot: scene('starline', 'a'), sessionGeneration: 3 },
  })
  await flushPromises()
  expect(view.find('.scene-candidate').exists()).toBe(false)
  expect(view.find('svg').exists()).toBe(true)
  view.unmount()
})

it('shows only the current 1.2.0 role and drops the previous image', async () => {
  vi.stubEnv('VITE_SCENE_CANDIDATES', '1')
  const plate = await loadScenePlate('starline', '1.2.0', 'a', 'survey')
  expect(plate?.alt).toContain('不含轨道编号')
  expect((await loadScenePlate('starline', '1.2.0', 'b', 'survey'))?.alt).toContain('不含功率读数')
  expect((await loadScenePlate('lighthouse', '1.2.0', 'a', 'calibration'))?.alt).toContain(
    '不含角度',
  )
  expect((await loadScenePlate('lighthouse', '1.2.0', 'b', 'calibration'))?.alt).toContain(
    '不含落点名称',
  )
  expect(await loadScenePlate('starline', '1.0.0', 'a', 'survey')).toBeNull()
  const view = mount(SceneRenderer, {
    props: { snapshot: scene('starline', 'a'), sessionGeneration: 3 },
  })
  await settle(view, '.scene-candidate')
  const image = view.get('.scene-candidate')
  expect(image.attributes('src')).toBe(plate?.src)
  expect(image.attributes('data-review')).toBe('production_candidate')
  expect(view.text()).toContain('尚未签核')
  const next = await loadScenePlate('starline', '1.2.0', 'b', 'survey')
  await view.setProps({ snapshot: scene('starline', 'b') })
  await settle(view, '.scene-candidate', next?.src)
  expect(view.get('.scene-candidate').attributes('src')).toBe(next?.src)
  expect(view.find(`img[src="${plate?.src}"]`).exists()).toBe(false)
  await view.setProps({ snapshot: scene('starline', 'a', '1.1.0') })
  await flushPromises()
  expect(view.find('.scene-candidate').exists()).toBe(false)
  await view.setProps({ sessionGeneration: undefined })
  expect(view.find('img').exists()).toBe(false)
  view.unmount()
})

it('restores the SVG after a stale or current candidate error without blocking the hotspot', async () => {
  vi.stubEnv('VITE_SCENE_CANDIDATES', '1')
  const view = mount(SceneRenderer, {
    props: { snapshot: scene('lighthouse', 'b'), sessionGeneration: 1 },
  })
  await settle(view, '.scene-candidate')
  const image = view.get('.scene-candidate').element as HTMLImageElement
  const current = image.dataset.ticket
  image.dataset.ticket = '0'
  await view.get('.scene-candidate').trigger('error')
  expect(view.find('.scene-candidate').exists()).toBe(true)
  image.dataset.ticket = current
  await view.get('.scene-candidate').trigger('error')
  expect(view.find('.scene-candidate').exists()).toBe(false)
  expect(view.find('.prototype-sky').exists()).toBe(true)
  await view.get('.device-hotspot').trigger('click')
  expect(view.emitted('focusDevice')).toEqual([['emitter']])
  view.unmount()
})

it('lets a failed protected background fall back to the candidate plate', async () => {
  vi.stubEnv('VITE_SCENE_CANDIDATES', '1')
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response('test', { headers: { 'Content-Type': 'image/png' } })),
  )
  const snapshot = scene('starline', 'a')
  snapshot.presentation.background = {
    asset_id: 'background_one',
    kind: 'image',
    alt_text: 'TEST-ONLY',
    transcript: null,
  }
  const view = mount(SceneRenderer, { props: { snapshot, sessionGeneration: 4 } })
  await flushPromises()
  expect(view.find('.scene-background').exists()).toBe(true)
  expect(view.find('.scene-candidate').exists()).toBe(false)
  await view.get('.scene-background').trigger('error')
  await settle(view, '.scene-candidate')
  expect(view.find('.scene-background').exists()).toBe(false)
  expect(view.get('.scene-candidate').attributes('data-review')).toBe('production_candidate')
  view.unmount()
})

it('hides every plate without a session, and after a 401 until a new session exists', async () => {
  vi.stubEnv('VITE_SCENE_CANDIDATES', '1')
  const idle = mount(SceneRenderer, { props: { snapshot: scene('starline', 'a') } })
  await flushPromises()
  expect(idle.find('img').exists()).toBe(false)
  idle.unmount()
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(null, { status: 401 })),
  )
  const denied = scene('starline', 'b')
  denied.presentation.background = {
    asset_id: 'background_one',
    kind: 'image',
    alt_text: 'TEST-ONLY',
    transcript: null,
  }
  const view = mount(SceneRenderer, { props: { snapshot: denied, sessionGeneration: 2 } })
  await flushPromises()
  expect(view.emitted('sessionExpired')).toEqual([[2]])
  expect(view.find('.scene-candidate').exists()).toBe(false)
  await view.setProps({ snapshot: scene('lighthouse', 'a'), sessionGeneration: 3 })
  await settle(view, '.scene-candidate')
  expect(view.get('.scene-candidate').attributes('src')).toContain('lighthouse-a-tower')
  expect(view.find('img[src*="starline-b-cab"]').exists()).toBe(false)
  view.unmount()
  await flushPromises()
})

it('keeps the newer plate when an older request resolves afterwards', async () => {
  held.enabled = true
  const view = mount(SceneRenderer, {
    props: { snapshot: scene('starline', 'a'), sessionGeneration: 8 },
  })
  await flushPromises()
  await view.setProps({ snapshot: scene('starline', 'b') })
  await flushPromises()
  expect(held.resolvers).toHaveLength(2)
  held.resolvers[1]!({ src: '/starline-b.png', alt: 'b', key: 'b' })
  await flushPromises()
  held.resolvers[0]!({ src: '/starline-a.png', alt: 'a', key: 'a' })
  await flushPromises()
  expect(view.get('.scene-candidate').attributes('src')).toBe('/starline-b.png')
  const image = view.get('.scene-candidate').element as HTMLImageElement
  image.dataset.ticket = '0'
  await view.get('.scene-candidate').trigger('error')
  expect(view.get('.scene-candidate').attributes('src')).toBe('/starline-b.png')
  view.unmount()
  held.resolvers[0]!({ src: '/late.png', alt: 'late', key: 'late' })
  await flushPromises()
})
