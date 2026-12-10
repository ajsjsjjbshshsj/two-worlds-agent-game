<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { GameSnapshot } from '../../types/game'
import { ApiError } from '../../services/http'
import { protectedImage } from '../../services/media'
import {
  CausalPerformance,
  type PerformanceState,
  type PerformanceId,
} from '../../services/causal-performance'
import { animatePerformance } from '../../services/performance-animation'
import LighthouseScene from './LighthouseScene.vue'
import { loadScenePlate, type ScenePlate } from './scene-plates'
import StarlineScene from './StarlineScene.vue'
import { deviceLabel } from './device-labels'
import { choiceLabel, fieldLabel } from './game-labels'
import { roleName, sceneLabel } from './story-labels'
const demo = import.meta.env.VITE_DEMO_MODE === 'true'
const props = defineProps<{ snapshot: GameSnapshot; sessionGeneration?: number }>(),
  emit = defineEmits<{ focusDevice: [id: string]; sessionExpired: [generation: number] }>()
const svg = ref<SVGSVGElement | null>(null)
const performance = ref<PerformanceState>({ active: null, failed: false })
const performanceLabels: Record<PerformanceId, string> = {
  'clock-power-on': '电路正在点亮，时钟箱已通电。',
  'echo-ready': '声呐已具备扫描条件，回声波正在展开。',
  'beam-focus': '光束已清晰，当前授权落点正在显现。',
  'clock-repaired': '时钟维修已完成，机械正在恢复运转。',
  'route-ready': '维修结果已确认，航道已具备确认条件。',
  'track-scan': '扫描结果已确认，轨道定位正在显现。',
  'rail-connected': '导轨已连接，接口正在点亮。',
  'lighthouse-ending': '共同结局已确认，灯塔演出正在播放。',
  'starline-ending': '共同结局已确认，列车演出正在播放。',
}
const query =
  typeof window.matchMedia === 'function'
    ? window.matchMedia('(prefers-reduced-motion: reduce)')
    : null
const coordinator = new CausalPerformance(
  async (effect, signal) => {
    await nextTick()
    if (signal.aborted) return
    if (!svg.value) throw new Error('Scene unavailable')
    await animatePerformance(svg.value, effect, signal)
  },
  (state) => {
    performance.value = state
  },
)
function motionPreference() {
  coordinator.setMotionAllowed(!query?.matches && !document.hidden)
}
function pageHidden() {
  coordinator.reset()
}
motionPreference()
watch(
  () => [props.snapshot, props.sessionGeneration],
  () => coordinator.update(props.snapshot, props.sessionGeneration),
  { immediate: true, flush: 'sync' },
)
onMounted(() => {
  query?.addEventListener('change', motionPreference)
  document.addEventListener('visibilitychange', motionPreference)
  window.addEventListener('pagehide', pageHidden)
})
onBeforeUnmount(() => {
  coordinator.reset()
  query?.removeEventListener('change', motionPreference)
  document.removeEventListener('visibilitychange', motionPreference)
  window.removeEventListener('pagehide', pageHidden)
})
const images = ref<{ id: string; url: string; alt: string; layer: string | null }[]>([]),
  failed = ref(false),
  backgroundFailed = ref(false),
  sessionRejected = ref(false),
  plate = ref<ScenePlate | null>(null),
  plateFailed = ref(false),
  plateTicket = ref(0)
let generation = 0,
  controller: AbortController | null = null,
  disposals: (() => void)[] = []
function clear() {
  generation++
  controller?.abort()
  disposals.forEach((f) => f())
  disposals = []
  images.value = []
  backgroundFailed.value = false
}
watch(
  () => [props.snapshot, props.sessionGeneration],
  async () => {
    clear()
    failed.value = false
    const current = generation
    controller = new AbortController()
    const sessionGeneration = props.sessionGeneration
    if (sessionGeneration === undefined) return
    const background = props.snapshot.presentation.background
    const refs = [
      ...(background?.kind === 'image' ? [{ asset: background, layer: null }] : []),
      ...props.snapshot.presentation.cues.flatMap((cue) =>
        cue.assets
          .filter((asset) => asset.kind === 'image')
          .map((asset) => ({ asset, layer: cue.id })),
      ),
    ]
    // Fetch once per asset, preserving distinct background/cue placements.
    for (const asset of new Map(refs.map((r) => [r.asset.asset_id, r.asset])).values()) {
      if (current !== generation) return
      try {
        const image = await protectedImage(props.snapshot.id, asset.asset_id, controller.signal)
        if (current !== generation) {
          image.dispose()
          return
        }
        disposals.push(image.dispose)
        for (const placement of refs.filter((r) => r.asset.asset_id === asset.asset_id))
          images.value.push({
            id: asset.asset_id,
            url: image.url,
            alt: placement.asset.alt_text,
            layer: placement.layer,
          })
      } catch (cause) {
        if (current !== generation) return
        if (cause instanceof ApiError && cause.status === 401) {
          sessionRejected.value = true
          emit('sessionExpired', sessionGeneration)
          return
        }
        if (background?.kind === 'image' && asset.asset_id === background.asset_id)
          backgroundFailed.value = true
        failed.value = true
      }
    }
  },
  { immediate: true },
)
function imageFailed(id: string) {
  failed.value = true
  if (props.snapshot.presentation.background?.asset_id === id) backgroundFailed.value = true
  images.value = images.value.filter((image) => image.id !== id)
}
function candidateFailed(event: Event) {
  const img = (event.currentTarget ?? event.target) as HTMLImageElement | null
  if (img?.dataset.ticket !== String(plateTicket.value)) return
  plateFailed.value = true
  plate.value = null
}
watch(
  () => props.sessionGeneration,
  () => {
    sessionRejected.value = false
  },
)
watch(
  () =>
    [
      props.sessionGeneration,
      props.snapshot.id,
      props.snapshot.script_id,
      props.snapshot.script_version,
      props.snapshot.role,
      props.snapshot.scene_id,
      props.snapshot.presentation.background?.kind === 'image',
      images.value.some((image) => image.layer === null),
      backgroundFailed.value,
      sessionRejected.value,
    ] as const,
  async ([
    session,
    ,
    scriptId,
    version,
    role,
    sceneId,
    expectsBackground,
    ready,
    broken,
    rejected,
  ]) => {
    const ticket = ++plateTicket.value
    if (session === undefined || rejected || ready || (expectsBackground && !broken)) {
      plate.value = null
      plateFailed.value = false
      return
    }
    const next = await loadScenePlate(scriptId, version, role, sceneId)
    if (ticket !== plateTicket.value) return
    plateFailed.value = false
    if (plate.value?.src === next?.src) return
    plate.value = next
  },
  { immediate: true },
)
const candidate = computed(() => (plateFailed.value ? null : plate.value))
onBeforeUnmount(() => {
  plateTicket.value += 1
  clear()
})
// Rendering receives effects, not partner devices, prose, conditions or puzzle rules.
const visual = computed(() =>
  Object.fromEntries((props.snapshot.presentation.visual_state ?? []).map((v) => [v.id, v.value])),
)
</script>
<template>
  <section
    class="scene-world"
    :class="[snapshot.script_id, snapshot.role, snapshot.scene_id]"
    :aria-label="`${roleName(snapshot.script_id, snapshot.role)} · ${sceneLabel(snapshot.script_id, snapshot.scene_id)}`"
  >
    <p v-if="demo" class="scene-caption">
      原创 SVG/CSS 原型 · 非正式美术 · {{ sceneLabel(snapshot.script_id, snapshot.scene_id) }}
    </p>
    <p v-if="candidate" class="scene-caption" data-review="production_candidate">
      内部候选美术 · 尚未签核，不能用于正式发行。
    </p>
    <div class="scene-stage" :data-stage="`${snapshot.script_id}-${snapshot.scene_id}`">
      <img
        v-for="image in images.filter((i) => i.layer === null)"
        :key="image.id"
        class="scene-background"
        :src="image.url"
        :alt="image.alt"
        @error="imageFailed(image.id)"
      />
      <img
        v-if="candidate"
        :key="candidate.key"
        class="scene-candidate"
        :src="candidate.src"
        :alt="candidate.alt"
        :data-ticket="plateTicket"
        data-review="production_candidate"
        @error="candidateFailed"
      />
      <svg
        ref="svg"
        viewBox="0 0 800 430"
        role="img"
        :aria-label="
          sceneLabel(snapshot.script_id, snapshot.scene_id) + (demo ? '原型场景' : '场景画面')
        "
      >
        <rect class="prototype-sky" width="800" height="430" fill="#102b46" />
        <circle
          :cx="snapshot.role === 'a' ? 640 : 160"
          cy="75"
          r="35"
          fill="#e3bd7a"
          opacity=".7"
        />
        <path class="scene-ground" d="M0 285 Q190 235 390 285 T800 280 V430 H0Z" fill="#0d2537" />
        <LighthouseScene
          v-if="snapshot.script_id === 'lighthouse'"
          :stage="snapshot.scene_id"
          :role="snapshot.role"
          :visual="visual"
          :ending="snapshot.public.ending"
        />
        <StarlineScene
          v-else-if="snapshot.script_id === 'starline'"
          :stage="snapshot.scene_id"
          :role="snapshot.role"
          :visual="visual"
          :ending="snapshot.public.ending"
        />
        <g v-if="snapshot.scene_id === 'decision'" data-visual="joint-choice">
          <path
            d="M300 365L250 410M300 365L350 410M500 365L450 410M500 365L550 410"
            stroke="#e3bd7a"
            stroke-width="5"
          />
          <circle cx="300" cy="350" r="12" fill="#c7d9d9" />
          <circle cx="500" cy="350" r="12" fill="#c7d9d9" />
        </g>
        <g
          v-if="snapshot.scene_id === 'completed'"
          data-visual="ending"
          :data-ending="snapshot.public.ending"
        >
          <path d="M360 380l25 22 55-60" stroke="#91d4c5" stroke-width="9" fill="none" />
        </g>
      </svg>
      <img
        v-for="image in images.filter((i) => i.layer !== null)"
        :key="image.layer + image.id"
        class="scene-overlay"
        :data-cue="image.layer"
        :src="image.url"
        :alt="image.alt"
        @error="imageFailed(image.id)"
      />
    </div>
    <div v-if="!snapshot.completed" class="scene-hotspots">
      <button
        v-for="(fields, id) in snapshot.personal.devices"
        :key="id"
        class="device-hotspot"
        type="button"
        :aria-controls="'device-' + id"
        @click="emit('focusDevice', String(id))"
      >
        {{ deviceLabel(String(id))
        }}<span v-for="(value, key) in fields" :key="key"
          >{{ fieldLabel(key) }}：{{ choiceLabel(key, value) }}</span
        >
      </button>
    </div>
    <p
      v-if="performance.active"
      class="performance-status"
      role="status"
      :data-performance="performance.active.id"
      :data-performance-key="performance.active.key"
    >
      {{ performanceLabels[performance.active.id] }}
    </p>
    <div
      v-if="performance.active?.skippable"
      class="key-performance"
      role="group"
      aria-label="关键演出控制"
    >
      <button type="button" @click="coordinator.skip()">跳过演出</button>
      <p>结局已由服务端确认，可随时跳过并继续查看。跳过不会改变存档。</p>
    </div>
    <p v-if="performance.failed" class="notice" role="status">
      演出暂不可用，已显示服务端确认的最终状态，仍可继续操作。
    </p>
    <p class="help">画面仅使用服务端确认的本人设备及授权视觉反馈；未知状态不推测。</p>
    <p v-if="failed" class="notice" role="status">
      图片暂不可用，仍可使用设备、观察文字与行动操作。
    </p>
  </section>
</template>
<style scoped>
.key-performance {
  padding: 0 1.5rem 1rem;
}
.key-performance button {
  position: sticky;
  bottom: calc(1rem + env(safe-area-inset-bottom, 0px));
  z-index: 30;
  background: #142f44;
  color: #e5edf0;
  border: 1px solid #bca477;
  border-radius: 0.5rem;
  padding: 0.65rem 1rem;
  min-width: 44px;
  min-height: 44px;
}
.performance-status {
  padding-inline: 1.5rem;
  color: #b7e4d8;
}
.scene-stage {
  position: relative;
  isolation: isolate;
}
.scene-stage > svg {
  position: relative;
  z-index: 1;
}
.scene-background,
.scene-candidate,
.scene-overlay {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  max-height: none;
  pointer-events: none;
}
.scene-background,
.scene-candidate {
  z-index: 0;
  object-fit: cover;
}
.scene-overlay {
  z-index: 2;
  object-fit: contain;
}
.scene-stage:has(.scene-background) .prototype-sky {
  opacity: 0.2;
}
.scene-stage:has(.scene-candidate) .prototype-sky {
  opacity: 0.12;
}
.scene-stage:has(.scene-candidate) .scene-ground {
  opacity: 0.42;
}
</style>
