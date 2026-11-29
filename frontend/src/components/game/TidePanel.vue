<script setup lang="ts">
import type { LighthouseTide, TideCommand } from '../../types/game'

const props = defineProps<{ tide: LighthouseTide; role: 'a' | 'b'; disabled: boolean }>()
const emit = defineEmits<{ command: [kind: TideCommand, choice?: string] }>()
const can = (kind: TideCommand) => props.tide.commands.includes(kind)
const phases: Record<LighthouseTide['phase'], string> = {
  wait_repair: '先校准并修复时钟。',
  wait_power: '扫描已暂停。恢复供电后，请重新扫描。',
  collecting: '等待潮汐范围和初扫。',
  ready_for_rescan: '两份证据已齐，可以定向复扫。',
  verified: '定向复扫已通过，等待确认航路。',
  confirmed: '航路已确认。',
}
const modes = [
  { value: 'quick', label: '快速粗测' },
  { value: 'outer', label: '外缘扫描' },
  { value: 'coastal', label: '沿岸细扫' },
]
</script>

<template>
  <section class="resource-panel tide-panel" aria-labelledby="tide-heading">
    <h2 id="tide-heading">时钟与潮汐档案</h2>
    <div role="status">
      <p>{{ tide.status }}</p>
      <p>{{ tide.calibrated ? '首次校准已完成。' : '尚未完成校准。' }} {{ phases[tide.phase] }}</p>
      <p v-if="tide.stale">先前部分证据已失效，请使用当前的范围和重新采集的读数。</p>
      <template v-if="role === 'a'">
        <p v-if="tide.reading">{{ tide.reading }}</p>
        <p v-if="tide.submitted">已提交的潮汐范围 · {{ tide.submitted }}</p>
      </template>
      <template v-else>
        <p v-if="tide.range_id">搭档已提交潮汐证据。</p>
        <p v-if="tide.scan">{{ tide.scan }}</p>
      </template>
    </div>
    <div class="tide-controls">
      <template v-if="can('stabilize_supply')">
        <button
          type="button"
          :disabled="disabled"
          @click="emit('command', 'stabilize_supply', 'direct')"
        >
          选择直送
        </button>
        <button
          type="button"
          :disabled="disabled"
          @click="emit('command', 'stabilize_supply', 'steady')"
        >
          选择稳流
        </button>
      </template>
      <template v-if="can('align_clock_index')">
        <button
          type="button"
          :disabled="disabled"
          @click="emit('command', 'align_clock_index', 'scratch')"
        >
          复位到擦痕
        </button>
        <button
          type="button"
          :disabled="disabled"
          @click="emit('command', 'align_clock_index', 'rest')"
        >
          复位到静止刻线
        </button>
      </template>
      <template v-if="can('inspect_tide_record')">
        <button
          v-for="record in tide.records"
          :key="record.key"
          type="button"
          :disabled="disabled"
          @click="emit('command', 'inspect_tide_record', record.key)"
        >
          读取{{ record.label }}
        </button>
      </template>
      <button
        v-if="can('submit_tide_range')"
        type="button"
        :disabled="disabled"
        @click="emit('command', 'submit_tide_range')"
      >
        提交潮汐范围
      </button>
      <template v-if="can('scan_tide_sweep')">
        <button
          v-for="mode in modes"
          :key="mode.value"
          type="button"
          :disabled="disabled"
          @click="emit('command', 'scan_tide_sweep', mode.value)"
        >
          {{ mode.label }}
        </button>
      </template>
      <button
        v-if="can('verify_tide_sweep')"
        type="button"
        :disabled="disabled"
        @click="emit('command', 'verify_tide_sweep')"
      >
        定向复扫
      </button>
      <button
        v-if="can('confirm_route')"
        type="button"
        :disabled="disabled"
        @click="emit('command', 'confirm_route')"
      >
        确认航路
      </button>
    </div>
  </section>
</template>

<style scoped>
.tide-panel {
  margin-block: 1rem;
}
.tide-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.tide-controls button {
  min-height: 2.75rem;
}
</style>
