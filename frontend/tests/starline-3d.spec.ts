import { mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import { starlineView } from '../src/3d/scenes/starline'
import CutscenePreview from '../src/3d/cutscenes/CutscenePreview.vue'
import { parseGame } from '../src/types/game'
import { game } from './game-fixture'

it('maps only the confirmed effects visible from each station', () => {
  const source = parseGame({ ...game(), script_id: 'starline', scene_id: 'survey' })
  source.presentation.visual_state = [
    { id: 'gate_position', value: 'east' },
    { id: 'echo_available', value: true },
    { id: 'rail_connected', value: true },
  ]
  source.personal.devices = { echo_gate: {} }
  expect(starlineView(source)).toMatchObject({
    platform: true,
    gate: 'east',
    echo: false,
    hotspot: 'echo_gate',
  })
  expect(starlineView({ ...source, role: 'b', scene_id: 'boarding' })).toEqual({
    platform: false,
    stage: 'boarding',
    gate: undefined,
    echo: true,
    connected: true,
    hotspot: null,
  })
  expect(starlineView({ ...source, script_id: 'lighthouse' })).toBeNull()
})
it.each(['ended', 'skipped'] as const)('finishes a local preview once on %s', async (reason) => {
  const play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue()
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {})
  const w = mount(CutscenePreview, { props: { src: '/local-test.webm' } })
  expect(play).not.toHaveBeenCalled()
  await w.get('button').trigger('click')
  expect(play).toHaveBeenCalledOnce()
  if (reason === 'skipped') await w.get('button').trigger('click')
  await w.get('video').trigger('ended')
  expect(w.emitted('finished')).toEqual([[reason]])
  w.unmount()
})
