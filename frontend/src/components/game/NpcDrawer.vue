<script setup lang="ts">
import { ref } from 'vue'
import type { DialogueTurn, NpcView } from '../../types/game'

const props = defineProps<{ npc: NpcView; dialogue: DialogueTurn[]; disabled: boolean }>()
const emit = defineEmits<{ question: [value: string] }>()
const input = ref('')
const revealed = ref(0)

function ask() {
  const question = input.value.trim()
  if (!question || props.disabled || !props.npc.can_talk) return
  emit('question', question)
  input.value = ''
}
</script>

<template>
  <details class="resource-panel npc-drawer">
    <summary>询问{{ npc.name }}</summary>
    <p>只有你能看到这段对话。</p>
    <dl v-if="dialogue.length" aria-live="polite">
      <template v-for="(turn, index) in dialogue" :key="index">
        <dt>{{ turn.question }}</dt>
        <dd><small v-if="turn.mode === 'demo'">固定试玩回复 · </small>{{ turn.answer }}</dd>
      </template>
    </dl>
    <form v-if="npc.can_talk" @submit.prevent="ask">
      <label for="npc-question">你的问题</label>
      <textarea id="npc-question" v-model="input" :disabled="disabled" maxlength="1000" />
      <button type="submit" :disabled="disabled || !input.trim()">发送问题</button>
    </form>
    <section v-if="npc.hints.length" aria-label="当前场景提示">
      <p v-for="hint in npc.hints.slice(0, revealed)" :key="hint.level">
        提示 {{ hint.level }} · {{ hint.text }}
      </p>
      <button v-if="revealed < npc.hints.length" type="button" @click="revealed++">
        {{ revealed ? '查看下一条提示' : '查看场景提示' }}
      </button>
    </section>
  </details>
</template>
