<script setup lang="ts">
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { mountStation } from './core/host'
import { starlineView } from './scenes/starline'
import type { GameSnapshot } from '../types/game'
import CutscenePreview from './cutscenes/CutscenePreview.vue'
import clip from './assets/track-study.webm?url'
const props = defineProps<{ snapshot: GameSnapshot }>()
const emit = defineEmits<{ focusDevice: [id: string] }>()
const view = computed(() => starlineView(props.snapshot))
const canvas = ref<HTMLCanvasElement>(),
  marker = ref<HTMLButtonElement>(),
  failed = ref(false)
let host: ReturnType<typeof mountStation> | undefined
const attempt = ref(0)
async function retry() {
  attempt.value++
  failed.value = false
  await nextTick()
  start()
}
function release() {
  host?.dispose()
  host = undefined
}
function start() {
  if (!canvas.value || !view.value) return
  failed.value = false
  try {
    host = mountStation(
      canvas.value,
      view.value,
      (x, y) => {
        if (marker.value) {
          marker.value.style.left = x + '%'
          marker.value.style.top = y + '%'
        }
      },
      () => {
        failed.value = true
        release()
      },
    )
  } catch {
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
        v-if="view.hotspot"
        ref="marker"
        type="button"
        @click="emit('focusDevice', view.hotspot)"
      >
        {{ view.platform ? '查看回声闸' : '查看能源面板' }}
      </button>
    </div>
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
  height: clamp(15rem, 45vh, 28rem);
}
.stage button {
  position: absolute;
  transform: translate(-50%, -100%);
  min-height: 44px;
}
</style>
