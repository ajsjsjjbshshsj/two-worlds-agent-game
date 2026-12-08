import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import SceneRenderer from '../src/components/game/SceneRenderer.vue'
import { scenePlate } from '../src/components/game/scene-plates'
import { parseGame } from '../src/types/game'
import { game } from './game-fixture'

function scene(script: string, role: string) {
  return parseGame({
    ...game(),
    script_id: script,
    role,
    scene_id: script === 'lighthouse' ? 'calibration' : 'survey',
    presentation: { background: null, cues: [] },
  })
}

it('shows one role plate during a session and releases it when the session ends', async () => {
  const plate = scenePlate('starline', 'a')
  expect(plate?.alt).toContain('不含轨道编号')
  expect(scenePlate('starline', 'b')?.alt).toContain('不含功率读数')
  expect(scenePlate('lighthouse', 'a')?.alt).toContain('不含角度')
  expect(scenePlate('lighthouse', 'b')?.alt).toContain('不含落点名称')
  const view = mount(SceneRenderer, {
    props: { snapshot: scene('starline', 'a'), sessionGeneration: 3 },
  })
  const image = view.get('.scene-candidate')
  expect(image.attributes('src')).toBe(plate?.src)
  expect(image.attributes('data-review')).toBe('production_candidate')
  expect(view.find('.scene-background').exists()).toBe(false)
  await view.setProps({ sessionGeneration: undefined })
  expect(view.find('img').exists()).toBe(false)
  view.unmount()
})

it('does not show the partner plate or a plate without a session', () => {
  const view = mount(SceneRenderer, {
    props: { snapshot: scene('lighthouse', 'b'), sessionGeneration: 1 },
  })
  expect(view.get('.scene-candidate').attributes('src')).toBe(scenePlate('lighthouse', 'b')?.src)
  expect(view.get('.scene-candidate').attributes('src')).not.toBe(
    scenePlate('lighthouse', 'a')?.src,
  )
  const idle = mount(SceneRenderer, { props: { snapshot: scene('starline', 'b') } })
  expect(idle.find('img').exists()).toBe(false)
  view.unmount()
  idle.unmount()
})
