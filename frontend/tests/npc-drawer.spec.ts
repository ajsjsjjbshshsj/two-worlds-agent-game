import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import NpcDrawer from '../src/components/game/NpcDrawer.vue'

it('displays the role’s reply and reveals current-scene hints in order', async () => {
  const drawer = mount(NpcDrawer, {
    props: {
      npc: {
        name: '潮汐记录员',
        can_talk: true,
        hints: [
          { level: 1, text: '先检查记录' },
          { level: 2, text: '交换观察' },
        ],
      },
      disabled: false,
      dialogue: [
        {
          question: '玩家问题',
          answer: '记录员回复',
          mode: 'demo',
          created_at: '2026-12-02T00:00:00Z',
        },
      ],
    },
  })
  expect(drawer.get('summary').text()).toBe('询问潮汐记录员')
  expect(drawer.text()).toContain('记录员回复')
  expect(drawer.text()).toContain('固定试玩回复')
  expect(drawer.text()).not.toContain('交换观察')
  await drawer.get('section button').trigger('click')
  expect(drawer.text()).toContain('先检查记录')
  expect(drawer.text()).not.toContain('交换观察')
  await drawer.get('section button').trigger('click')
  expect(drawer.text()).toContain('交换观察')
  await drawer.get('textarea').setValue(' 下一步呢？ ')
  await drawer.get('form').trigger('submit')
  expect(drawer.emitted('question')).toEqual([['下一步呢？']])
  await drawer.setProps({ disabled: true })
  await drawer.get('textarea').setValue('离线提问')
  await drawer.get('form').trigger('submit')
  expect(drawer.emitted('question')).toHaveLength(1)
})
