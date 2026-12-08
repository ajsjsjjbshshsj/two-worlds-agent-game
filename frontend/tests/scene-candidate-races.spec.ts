import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import SceneRenderer from '../src/components/game/SceneRenderer.vue'
import { parseGame } from '../src/types/game'
import { game } from './game-fixture'

const resolvers: Array<(plate: { src: string; alt: string; key: string } | null) => void> = []

vi.mock('../src/components/game/scene-plates', () => ({
  sceneCandidatesEnabled: () => true,
  allowsScenePlate: () => true,
  loadScenePlate: () =>
    new Promise((resolve) => {
      resolvers.push(resolve)
    }),
}))

afterEach(() => {
  resolvers.length = 0
})

function scene(script: string, role: string, id = 'save_one') {
  return parseGame({
    ...game(),
    id,
    script_id: script,
    script_version: '1.2.0',
    role,
    scene_id: script === 'lighthouse' ? 'calibration' : 'survey',
    presentation: { background: null, cues: [] },
  })
}

function plate(src: string) {
  return { src, alt: src, key: src }
}

it('keeps the newer plate when the older image resolves last', async () => {
  const view = mount(SceneRenderer, {
    props: { snapshot: scene('starline', 'a'), sessionGeneration: 1 },
  })
  await flushPromises()
  await view.setProps({ snapshot: scene('starline', 'b') })
  await flushPromises()
  expect(resolvers).toHaveLength(2)
  resolvers[1]!(plate('/starline-b.png'))
  await flushPromises()
  expect(view.get('.scene-candidate').attributes('src')).toBe('/starline-b.png')
  resolvers[0]!(plate('/starline-a.png'))
  await flushPromises()
  expect(view.get('.scene-candidate').attributes('src')).toBe('/starline-b.png')
  const image = view.get('.scene-candidate').element as HTMLImageElement
  const current = image.dataset.ticket
  image.dataset.ticket = '0'
  await view.get('.scene-candidate').trigger('error')
  expect(view.get('.scene-candidate').attributes('src')).toBe('/starline-b.png')
  image.dataset.ticket = current
  view.unmount()
  resolvers[0]!(plate('/after-unmount.png'))
  await flushPromises()
})

it('drops an in-flight plate when the save or script changes first', async () => {
  const view = mount(SceneRenderer, {
    props: { snapshot: scene('starline', 'a', 'save_one'), sessionGeneration: 4 },
  })
  await flushPromises()
  await view.setProps({ snapshot: scene('lighthouse', 'a', 'save_two') })
  await flushPromises()
  resolvers[1]!(plate('/lighthouse.png'))
  await flushPromises()
  resolvers[0]!(plate('/starline.png'))
  await flushPromises()
  expect(view.get('.scene-candidate').attributes('src')).toBe('/lighthouse.png')
  view.unmount()
})
