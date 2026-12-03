<script lang="ts">
export const gameSections = {
  actions: '行动',
  devices: '设备',
  clues: '线索',
  journal: '日志',
} as const
export type GameSection = keyof typeof gameSections
</script>

<script setup lang="ts">
defineProps<{ active: GameSection }>()
const emit = defineEmits<{ select: [section: GameSection] }>()
</script>

<template>
  <nav class="game-mobile-tabs" aria-label="手机游戏分区">
    <button
      v-for="(label, id) in gameSections"
      :key="id"
      type="button"
      :aria-pressed="active === id"
      :aria-controls="'pane-' + id"
      @click="emit('select', id)"
    >
      {{ label }}
    </button>
  </nav>
</template>
