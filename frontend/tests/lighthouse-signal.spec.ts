import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import SignalPanel from '../src/components/game/SignalPanel.vue'
import { parseGame, type LighthouseSignal } from '../src/types/game'
import { game } from './game-fixture'

const current = '4c062be4-5a3e-5562-96e9-1ca2f51ab3df'
const next = '2d667897-a1bc-5c92-8eea-f7d62d6ab5b8'
const signal: LighthouseSignal = {
  phase: 'open',
  contrast_confirmed: true,
  contrast_marked: false,
  challenge_id: current,
  beats: ['short', 'long'],
  commands: ['return_echo_reply'],
  private_hint: '仅供守灯人阅读',
}

describe('Lighthouse signal controls', () => {
  it('submits two selected beats against the displayed challenge and resets after replacement', async () => {
    const panel = mount(SignalPanel, { props: { signal, role: 'a', disabled: false } })
    const [first, second] = panel.findAll('select')
    await first!.setValue('long')
    await second!.setValue('short')
    await panel.get('form').trigger('submit')
    expect(panel.emitted('command')).toEqual([['return_echo_reply', current, ['long', 'short']]])
    await panel.setProps({ signal: { ...signal, challenge_id: next, beats: ['long', 'short'] } })
    expect(panel.get('button').attributes()).toHaveProperty('disabled')
  })

  it('renders the observatory status without the keeper’s private controls', async () => {
    const observer: LighthouseSignal = {
      ...signal,
      phase: 'responded',
      commands: ['verify_echo_reply'],
      private_hint: undefined,
    }
    const panel = mount(SignalPanel, { props: { signal: observer, role: 'b', disabled: false } })
    expect(panel.text()).toContain('回信已提交')
    expect(panel.text()).not.toContain('仅供守灯人')
    expect(panel.find('form').exists()).toBe(false)
    await panel.get('button').trigger('click')
    expect(panel.emitted('command')).toEqual([['verify_echo_reply', current]])
  })

  it('parses the optional signal payload and rejects keeper data sent to the observatory', () => {
    const original = game()
    const candidate = { ...original, personal: { ...original.personal, lighthouse_signal: signal } }
    expect(parseGame({ ...candidate, role: 'a' }).personal.lighthouse_signal).toEqual(signal)
    expect(() => parseGame({ ...candidate, role: 'b' })).toThrow()
    expect(parseGame(original).personal.lighthouse_signal).toBeUndefined()
  })
})
