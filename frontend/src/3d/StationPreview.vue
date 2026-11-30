<script setup lang="ts">
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { mountStation } from './core/host'
import { loadStation, stationDevices, starlineView } from './scenes/starline'
import type { GameSnapshot } from '../types/game'
import CutscenePreview from './cutscenes/CutscenePreview.vue'
import clip from './assets/track-study.webm?url'
const props = defineProps<{ snapshot: GameSnapshot }>()
const emit = defineEmits<{ focusDevice: [id: string] }>()
const view = computed(() => starlineView(props.snapshot))
const canvas = ref<HTMLCanvasElement>(),
  markers = ref<HTMLButtonElement[]>([]),
  failed = ref(false)
let host: ReturnType<typeof mountStation> | undefined
const attempt = ref(0)
const ready = ref(false)
let pending: AbortController | undefined
async function retry() {
  attempt.value++
  failed.value = false
  await nextTick()
  start()
}
function release() {
  pending?.abort()
  ready.value = false
  host?.dispose()
  host = undefined
}
async function start() {
  if (!canvas.value || !view.value) return
  failed.value = false
  const request = new AbortController()
  pending = request
  try {
    const station = await loadStation(view.value, request.signal)
    if (request.signal.aborted || !canvas.value || !view.value) {
      station.dispose()
      return
    }
    station.update(view.value)
    try {
      host = mountStation(
        canvas.value,
        station,
        (id, x, y) => {
          const marker = markers.value.find((button) => button.dataset.device === id)
          if (marker) {
            marker.style.left = x + '%'
            marker.style.top = y + '%'
          }
        },
        () => {
          failed.value = true
          release()
        },
      )
    } catch (error) {
      station.dispose()
      throw error
    }
    ready.value = true
  } catch {
    if (request.signal.aborted) return
    failed.value = true
    release()
  }
}
onMounted(start)
onBeforeUnmount(release)
watch(
  view,
  (v) => {
    if (v) host?.update(v)
  },
  { flush: 'post' },
)
</script>
<template>
  <section v-if="view" aria-label="星轨三维技术样板">
    <h2>{{ view.platform ? '站台记录员 · 回声闸' : '驾驶员 · 勘测台' }}</h2>
    <div v-show="!failed" class="stage">
      <canvas
        :key="attempt"
        ref="canvas"
        :aria-label="view.platform ? '轨道旁的站台与闸杆' : '驾驶室仪表与前窗'"
      ></canvas>
      <button
        v-show="ready"
        v-for="device in view.hotspots"
        :key="device"
        :data-device="device"
        ref="markers"
        type="button"
        @click="emit('focusDevice', device)"
      >
        {{ stationDevices[device] }}
      </button>
    </div>
    <p v-if="!ready && !failed" role="status">正在载入本侧场景…</p>
    <p v-if="failed" role="status">
      三维画面不可用，可使用下方场景和设备。
      <button type="button" @click="retry">重试三维画面</button>
    </p>
    <CutscenePreview :src="clip" />
  </section>
</template>
<style scoped>
.stage {
  position: relative;
  background: #1c3043;
}
canvas {
  display: block;
  width: 100%;
  aspect-ratio: 16 / 9;
  height: auto;
  max-height: 65vh;
}
@media (max-width: 550px) {
  canvas {
    aspect-ratio: 4 / 5;
  }
}
.stage button {
  position: absolute;
  transform: translate(-50%, -100%);
  min-height: 44px;
  padding-inline: 0.85rem;
  border: 1px solid #cfbb93;
  border-radius: 0.35rem;
  background: #12232deb;
  color: #ffe2ae;
  font: inherit;
}
</style>
