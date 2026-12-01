<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, shallowRef, watch } from 'vue'
import type { GameSnapshot } from '../../types/game'
import CutscenePlayer from './CutscenePlayer.vue'
import { cutsceneMedia, cutscenes } from './catalog'
import { CutsceneScheduler, type CutscenePlayback } from './scheduler'

const props = defineProps<{
  snapshot: GameSnapshot | null
  sessionGeneration: number
  ready: boolean
}>()
const emit = defineEmits<{ sessionExpired: [generation: number] }>()
const scheduler = new CutsceneScheduler(cutscenes)
const active = shallowRef<CutscenePlayback | null>(null)
const motion = window.matchMedia?.('(prefers-reduced-motion: reduce)')
const device = navigator as Navigator & {
  deviceMemory?: number
  connection?: EventTarget & { saveData?: boolean }
}
const staticMode = shallowRef(false)
let pageHidden = false
const media = computed(() =>
  active.value && props.snapshot ? cutsceneMedia(props.snapshot, active.value.job) : null,
)

function refresh() {
  if (scheduler.state.active) active.value = scheduler.state.active
  else active.value = scheduler.startNext()
}
function synchronize() {
  scheduler.setBlocked('background', document.hidden || pageHidden)
  scheduler.setBlocked('disconnected', !navigator.onLine || !props.ready || !props.snapshot)
  if (props.snapshot) scheduler.update(props.snapshot, props.sessionGeneration)
  refresh()
}
watch(() => [props.snapshot, props.sessionGeneration, props.ready], synchronize, {
  immediate: true,
})

function finish(playback: CutscenePlayback, outcome: 'completed' | 'skipped' | 'failed') {
  if (scheduler.finish(playback, outcome)) refresh()
}
function expired(playback: CutscenePlayback) {
  if (scheduler.state.active === playback) emit('sessionExpired', props.sessionGeneration)
}
function pagehide() {
  pageHidden = true
  synchronize()
}
function pageshow() {
  pageHidden = false
  synchronize()
}
function updateMotion() {
  staticMode.value = !!(
    motion?.matches ||
    device.connection?.saveData ||
    (device.deviceMemory && device.deviceMemory <= 2)
  )
}
updateMotion()
onMounted(() => {
  document.addEventListener('visibilitychange', synchronize)
  window.addEventListener('offline', synchronize)
  window.addEventListener('online', synchronize)
  window.addEventListener('pagehide', pagehide)
  window.addEventListener('pageshow', pageshow)
  motion?.addEventListener('change', updateMotion)
  device.connection?.addEventListener('change', updateMotion)
  synchronize()
})
onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', synchronize)
  window.removeEventListener('offline', synchronize)
  window.removeEventListener('online', synchronize)
  window.removeEventListener('pagehide', pagehide)
  window.removeEventListener('pageshow', pageshow)
  motion?.removeEventListener('change', updateMotion)
  device.connection?.removeEventListener('change', updateMotion)
  scheduler.dispose()
})
</script>

<template>
  <CutscenePlayer
    v-if="active && media"
    :key="sessionGeneration + ':' + active.job.key"
    :playback="active"
    :media="media"
    :static-mode="staticMode"
    @finish="finish"
    @session-expired="expired"
  />
</template>
