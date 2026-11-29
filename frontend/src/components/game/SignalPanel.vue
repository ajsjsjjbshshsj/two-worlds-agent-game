<script setup lang="ts">
import { ref, watch } from 'vue'
import type { Beat, LighthouseSignal, SignalCommand } from '../../types/game'

const props = defineProps<{ signal: LighthouseSignal; role: 'a' | 'b'; disabled: boolean }>()
const emit = defineEmits<{
  command: [kind: SignalCommand, challengeId: string | null, beats?: [Beat, Beat]]
}>()
const first = ref<Beat | ''>('')
const second = ref<Beat | ''>('')
watch(
  () => props.signal.challenge_id,
  () => {
    first.value = ''
    second.value = ''
  },
)
const phases = {
  idle: '尚未发起挑战',
  invalidated: '旧挑战已失效，请发起新挑战',
  open: '等待回信',
  responded: '回信已提交，等待复核',
  verified: '回信已核验，可以锁定',
  locked: '信号已锁定',
}
const labels: Record<SignalCommand, string> = {
  mark_beam_change: '标记光型变化',
  confirm_beam_contrast: '确认前后光束对照',
  send_echo_request: '发出挑战',
  return_echo_reply: '提交回信',
  verify_echo_reply: '核验回信',
  lock_signal: '锁定信号',
}
const beatLabel = (beat: Beat) => (beat === 'short' ? '短' : '长')
function answer() {
  if (first.value && second.value)
    emit('command', 'return_echo_reply', props.signal.challenge_id, [first.value, second.value])
}
</script>

<template>
  <section class="resource-panel" aria-label="信号验证">
    <h2>信号验证</h2>
    <p v-if="!signal.contrast_confirmed">
      {{
        signal.contrast_marked
          ? '已标记变化，等待观测端确认对照。'
          : role === 'a'
            ? '与观测端交流。保持角度不变，试切换连续光与脉冲。'
            : '读取海图、调整滤镜，和守灯人对照切换光型前后的光束。'
      }}
    </p>
    <p v-else role="status">{{ phases[signal.phase] }}</p>
    <p v-if="signal.private_hint && signal.phase !== 'locked'">{{ signal.private_hint }}</p>
    <p v-if="signal.beats">当前挑战：{{ signal.beats.map(beatLabel).join('、') }}</p>
    <p v-if="signal.own_reply">我的回信：{{ signal.own_reply.map(beatLabel).join('、') }}</p>
    <template v-for="kind in signal.commands" :key="kind">
      <form v-if="kind === 'return_echo_reply'" @submit.prevent="answer">
        <label
          >第一拍
          <select v-model="first" :disabled="disabled" required>
            <option disabled value="">请选择</option>
            <option value="short">短</option>
            <option value="long">长</option>
          </select>
        </label>
        <label
          >第二拍
          <select v-model="second" :disabled="disabled" required>
            <option disabled value="">请选择</option>
            <option value="short">短</option>
            <option value="long">长</option>
          </select>
        </label>
        <button type="submit" :disabled="disabled || !first || !second">{{ labels[kind] }}</button>
      </form>
      <button
        v-else
        type="button"
        :disabled="disabled"
        @click="emit('command', kind, signal.challenge_id)"
      >
        {{ kind === 'send_echo_request' && signal.challenge_id ? '更换挑战' : labels[kind] }}
      </button>
    </template>
  </section>
</template>
