import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import GameSectionTabs from '../src/components/game/GameSectionTabs.vue'
import ActionPanel from '../src/components/game/ActionPanel.vue'

it('links all mobile switches to their content and emits the selected section', async () => {
  const wrapper = mount(GameSectionTabs, { props: { active: 'actions' } })
  const tabs = wrapper.findAll('button')
  expect(tabs.map((tab) => tab.text())).toEqual(['行动', '设备', '线索', '日志'])
  expect(tabs[0]?.attributes('aria-pressed')).toBe('true')
  await tabs[1]?.trigger('click')
  expect(wrapper.emitted('select')).toEqual([['devices']])
  await wrapper.setProps({ active: 'devices' })
  expect(tabs[1]?.attributes('aria-controls')).toBe('pane-devices')
  expect(tabs[1]?.attributes('aria-pressed')).toBe('true')
})

it('renders progress and rejects another submission while a command is pending', async () => {
  const wrapper = mount(ActionPanel, {
    props: {
      busy: true,
      disabled: true,
      actions: [{ id: 'inspect', kind: 'inspect', parameters: [] }],
    },
  })
  expect(wrapper.get('button').text()).toBe('正在提交…')
  await wrapper.get('form').trigger('submit')
  expect(wrapper.emitted('command')).toBeUndefined()
})
