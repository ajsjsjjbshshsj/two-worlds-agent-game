<script setup lang="ts">
import { reactive, watch } from 'vue'
import { validParameter, type Action, type ParameterValue } from '../../types/game'
import { actionLabel, fieldLabel, parameterChoiceLabel } from './game-labels'
const props = defineProps<{
    actions: Action[]
    disabled: boolean
    busy?: boolean
    clues?: readonly { id: string; text: string }[]
  }>(),
  emit = defineEmits<{ command: [id: string, args: Record<string, unknown>] }>()
const drafts = reactive<Record<string, Record<string, ParameterValue>>>({})
watch(
  () => props.actions,
  (actions) => {
    for (const key of Object.keys(drafts)) delete drafts[key]
    for (const a of actions)
      drafts[a.id] = Object.fromEntries(
        a.parameters.map((p) => [
          p.id,
          p.choices[0] ??
            (p.value_type === 'boolean' ? false : p.value_type === 'integer' ? 0 : ''),
        ]),
      )
  },
  { immediate: true },
)
function send(a: Action) {
  const args = drafts[a.id]!
  if (!props.disabled && a.parameters.every((p) => validParameter(p, args[p.id])))
    emit('command', a.id, { ...args })
}
</script>
<template>
  <section class="resource-panel" aria-label="当前可用行动">
    <h2>我能做什么</h2>
    <p class="help">行动和参数由当前角色快照提供；点击后等待服务端确认。</p>
    <p v-if="disabled" role="status">
      当前暂不能提交新行动，请先确认连接、读取进度或核对待确认操作。
    </p>
    <p v-if="!actions.length">当前没有可提交的行动，请与搭档交流或刷新进度。</p>
    <form
      v-for="a in actions"
      :key="a.id"
      class="game-action"
      :data-kind="a.kind"
      :data-action="a.id"
      @submit.prevent="send(a)"
    >
      <h3>{{ actionLabel(a.kind) }}</h3>
      <label v-for="p in a.parameters" :key="p.id"
        >{{ fieldLabel(p.id)
        }}<select
          v-if="p.choices.length"
          :name="p.id"
          :disabled="disabled"
          :value="drafts[a.id]![p.id] === null ? -1 : p.choices.indexOf(drafts[a.id]![p.id]!)"
          @change="
            drafts[a.id]![p.id] =
              p.choices[Number(($event.target as HTMLSelectElement).value)] ?? null
          "
        >
          <option v-if="p.nullable" :value="-1">空值</option>
          <option
            v-for="(choice, index) in p.choices"
            :key="index"
            :value="index"
            :data-choice="String(choice)"
          >
            {{ parameterChoiceLabel(p.id, choice, index, clues) }}
          </option></select
        ><input
          v-else-if="p.value_type === 'boolean'"
          v-model="drafts[a.id]![p.id]"
          :name="p.id"
          type="checkbox"
          :disabled="disabled"
        /><input
          v-else-if="p.value_type === 'integer'"
          v-model.number="drafts[a.id]![p.id]"
          :name="p.id"
          type="number"
          step="1"
          :disabled="disabled"
        /><input
          v-else
          v-model="drafts[a.id]![p.id]"
          :name="p.id"
          :maxlength="p.max_length ?? undefined"
          :disabled="disabled"
        />
        <button
          v-if="p.nullable && !p.choices.length"
          type="button"
          :disabled="disabled"
          @click="drafts[a.id]![p.id] = null"
        >
          设置为空
        </button> </label
      ><button
        class="secondary"
        type="submit"
        :disabled="disabled || !a.parameters.every((p) => validParameter(p, drafts[a.id]?.[p.id]))"
      >
        {{ busy ? '正在提交…' : '确认 ' + actionLabel(a.kind) }}
      </button>
    </form>
  </section>
</template>
