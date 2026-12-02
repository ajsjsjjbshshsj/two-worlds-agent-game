import { describe, expect, it } from 'vitest'
import {
  actionLabel,
  choiceLabel,
  fieldLabel,
  parameterChoiceLabel,
} from '../src/components/game/game-labels'
import { deviceLabel } from '../src/components/game/device-labels'
import { roleName, sceneLabel, storyTitle } from '../src/components/game/story-labels'
import type { Scalar } from '../src/types/game'

interface Field {
  id: string
  choices?: Scalar[]
}
interface Script {
  metadata: { id: string; title: string; roles: { id: 'a' | 'b'; name: string }[] }
  scenes: { id: string; title: string }[]
  actions: { kind: string; parameters?: Field[] }[]
  devices: { id: string; fields: Field[] }[]
  clues: { id: string; shareable: boolean; text: string }[]
}
const stories = import.meta.glob<Script>('../../backend/src/twoworlds/content/scripts/*/*.json', {
  eager: true,
  import: 'default',
})

describe('published-schema UI labels', () => {
  it('exercises both stories and all six versions', () => {
    expect(Object.keys(stories)).toHaveLength(6)
  })
  for (const [file, script] of Object.entries(stories)) {
    it(file, () => {
      const { id, title, roles } = script.metadata
      expect(storyTitle(id)).toBe(title)
      for (const role of roles) expect(roleName(id, role.id)).toBe(role.name)
      for (const scene of script.scenes) expect(sceneLabel(id, scene.id)).toBe(scene.title)
      function checks(field: Field) {
        expect(fieldLabel(field.id), field.id).not.toBe('参数')
        for (const choice of field.choices ?? []) {
          expect(choiceLabel(field.id, choice), String(choice)).not.toBe('未知状态')
          if (typeof choice === 'string')
            expect(choiceLabel(field.id, choice)).toMatch(/\p{Script=Han}/u)
        }
      }
      for (const action of script.actions) {
        expect(actionLabel(action.kind), action.kind).not.toBe('执行行动')
        for (const field of action.parameters ?? []) checks(field)
      }
      for (const device of script.devices) {
        expect(deviceLabel(device.id), device.id).not.toBe('设备')
        for (const field of device.fields) checks(field)
      }
      for (const clue of script.clues.filter(({ shareable }) => shareable)) {
        expect(parameterChoiceLabel('clue_id', clue.id, 0, [clue])).toBe(clue.text)
      }
    })
  }
})
