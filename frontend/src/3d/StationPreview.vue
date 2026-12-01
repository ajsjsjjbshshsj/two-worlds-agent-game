<script setup lang="ts">
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { mountStation } from './core/host'
import { loadStation, stationDevices, starlineView } from './scenes/starline'
import { starlineLiveView } from './scenes/starline-live'
import type { GameSnapshot } from '../types/game'
import CutscenePreview from './cutscenes/CutscenePreview.vue'
import clip from './assets/track-study.webm?url'
const props = defineProps<{ snapshot: GameSnapshot; connected: boolean }>()
const emit = defineEmits<{ focusDevice: [id: string] }>()
const view = computed(() => {
  const base = starlineView(props.snapshot)
  return base && { ...base, live: starlineLiveView(props.snapshot) }
})
const phaseText = {
  no_batch: '等待测量批次',
  collecting: '正在测量',
  ready_to_verify: '双样本已就绪',
  verified: '定位已复核',
  published: '施工位置已发布',
  installed: '导轨已安装',
}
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
            marker.style.setProperty('--anchor-x', x + '%')
            marker.style.setProperty('--anchor-y', y + '%')
            marker.dataset.labelSide = x < 28 ? 'left' : x > 72 ? 'right' : 'center'
          }
        },
        () => {
          failed.value = true
          release()
        },
        () => props.connected,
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
  () => props.connected,
  (connected) => {
    if (!connected) host?.cancelPerformance()
  },
)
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
        :aria-label="stationDevices[device]"
        @click="emit('focusDevice', device)"
      >
        <span class="hotspot-dot" aria-hidden="true"></span>
        <span class="hotspot-label" aria-hidden="true">{{ stationDevices[device] }}</span>
      </button>
    </div>
    <p
      v-if="ready && view.live"
      role="status"
      class="station-status"
      :data-survey-phase="view.live.phase"
      :data-echo-verified="view.live.echoVerified"
    >
      {{ view.live.echoVerified ? '轨道回声已验证' : '轨道回声待验证' }} ·
      {{ phaseText[view.live.phase] }}
      <span v-if="view.live.segment"> · {{ view.live.segment }}</span>
    </p>
    <p v-if="!ready && !failed" role="status">正在载入本侧场景…</p>
    <p v-if="failed" role="status">
      三维画面不可用，可使用下方场景和设备。
      <button type="button" @click="retry">重试三维画面</button>
    </p>
    <CutscenePreview :key="snapshot.scene_id" :src="clip" />
  </section>
</template>
<style scoped>
.stage {
  position: relative;
  background: #1c3043;
}
.station-status {
  margin: 0.35rem 0 0.65rem;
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
  left: clamp(25px, var(--anchor-x, 50%), 100% - 25px);
  top: clamp(25px, var(--anchor-y, 50%), 100% - 25px);
  transform: translate(-50%, -50%);
  display: grid;
  place-items: center;
  width: 44px;
  min-height: 44px;
  padding: 0;
  border: 1px solid transparent;
  border-radius: 50%;
  background: transparent;
  color: #ffe2ae;
  font: inherit;
}
.stage button:focus-visible {
  z-index: 2;
  outline: 2px solid #fff0c9;
  outline-offset: -2px;
}
.hotspot-dot {
  width: 16px;
  height: 16px;
  border: 2px solid #ffdda1;
  border-radius: 50%;
  background: radial-gradient(circle, #ffdda1 24%, #17303c 36%);
  box-shadow:
    0 0 0 3px #0b1927bb,
    0 0 12px #edaa63a0;
}
.stage button:is(:hover, :focus-visible) .hotspot-dot {
  box-shadow:
    0 0 0 6px #e7b3714d,
    0 0 16px #ffca8f;
}
.stage button:active .hotspot-dot {
  transform: scale(0.8);
}
.hotspot-label {
  position: absolute;
  bottom: 100%;
  padding: 0.25rem 0.5rem;
  border-radius: 0.25rem;
  background: #0b1927;
  white-space: nowrap;
  opacity: 0;
  pointer-events: none;
}
.stage button[data-label-side='left'] .hotspot-label {
  left: 0;
}
.stage button[data-label-side='right'] .hotspot-label {
  right: 0;
}
.stage button:is(:hover, :focus-visible) .hotspot-label {
  opacity: 1;
}
@media (prefers-reduced-motion: no-preference) {
  .hotspot-dot {
    transition: transform 120ms ease-out;
  }
}
</style>
