<script setup lang="ts">
import type { EchoCommand, StarlineEcho } from '../../types/game'

defineProps<{ echo: StarlineEcho; disabled: boolean }>()
const emit = defineEmits<{ command: [kind: EchoCommand, position?: string] }>()
</script>

<template>
  <section class="resource-panel echo-panel" aria-labelledby="echo-heading">
    <h2 id="echo-heading">把回声送出去</h2>
    <p v-if="echo.verified" role="status">轨道回声已复核</p>
    <template v-if="echo.role === 'a'">
      <h3>吸声挡片</h3>
      <p v-if="echo.maintenance_hint">{{ echo.maintenance_hint }}</p>
      <p v-else>先检查站台检修记录。</p>
      <p v-if="echo.maintenance_hint && !echo.commands.length">打开东侧回声闸后可以调整挡片。</p>
      <div v-if="echo.commands.includes('set_echo_baffle')" class="echo-controls">
        <button
          v-for="option in echo.options"
          :key="option.position"
          type="button"
          :aria-pressed="echo.position === option.position"
          :disabled="disabled || echo.position === option.position"
          @click="emit('command', 'set_echo_baffle', option.position)"
        >
          {{ option.label }}
        </button>
      </div>
    </template>
    <template v-else>
      <h3>当前声呐轮廓</h3>
      <div v-if="echo.samples" class="echo-profile" aria-hidden="true">
        <span v-for="(sample, i) in echo.samples" :key="i" :style="{ height: sample + '%' }" />
      </div>
      <p role="status">{{ echo.readout }}</p>
      <button
        v-if="echo.commands.includes('capture_echo_profile')"
        type="button"
        :disabled="disabled"
        @click="emit('command', 'capture_echo_profile')"
      >
        采集回声轮廓
      </button>
    </template>
  </section>
</template>

<style scoped>
.echo-panel {
  margin-block: 1rem;
}
.echo-profile {
  display: flex;
  align-items: end;
  gap: 0.25rem;
  inline-size: min(16rem, 100%);
  block-size: 4rem;
  border-block-end: 1px solid currentColor;
}
.echo-profile span {
  flex: 1;
  min-block-size: 1px;
  background: currentColor;
}
.echo-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.echo-panel button {
  min-height: 2.75rem;
}
</style>
