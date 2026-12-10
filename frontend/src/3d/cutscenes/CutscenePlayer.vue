<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ApiError } from '../../services/http'
import { protectedAudio, protectedImage } from '../../services/media'
import { useAudioStore } from '../../stores/audio'
import type { CutsceneMedia } from './catalog'
import { playMedia } from './media-player'
import type { CutscenePlayback } from './scheduler'

const props = defineProps<{
  playback: CutscenePlayback
  media: CutsceneMedia
  staticMode: boolean
}>()
const emit = defineEmits<{
  finish: [playback: CutscenePlayback, outcome: 'completed' | 'skipped' | 'failed']
  sessionExpired: [playback: CutscenePlayback]
}>()
const audioSettings = useAudioStore()
const video = ref<HTMLVideoElement>()
const audio = ref<HTMLAudioElement>()
const position = ref(0)
const still = ref(props.staticMode || !props.media.video)
const videoFailed = ref(false)
const audioFailed = ref(false)
const audioPlaying = ref(false)
const audioUrl = ref('')
const posterUrl = ref('')
const resources = new AbortController()
let audioLoad: AbortController | undefined
let posterLoad: AbortController | undefined
let releaseVideo: (() => void) | undefined
let releaseAudio: (() => void) | undefined
let releaseAudioUrl: (() => void) | undefined
let releasePoster: (() => void) | undefined

const caption = computed(() =>
  still.value
    ? props.media.text
    : (props.media.captions.find(
        ({ start, end }) => position.value >= start && position.value < end,
      )?.text ?? ''),
)
const updateCaption = () => (position.value = video.value?.currentTime ?? 0)

function stopAudio() {
  audioLoad?.abort()
  audioLoad = undefined
  releaseAudio?.()
  releaseAudio = undefined
  releaseAudioUrl?.()
  releaseAudioUrl = undefined
  audioUrl.value = ''
  audioPlaying.value = false
}

function reportExpired(error: unknown) {
  if (error instanceof ApiError && error.status === 401) emit('sessionExpired', props.playback)
}

async function prepareAudio() {
  const asset = props.media.audio
  if (
    !asset ||
    resources.signal.aborted ||
    (still.value && !props.media.audioInStill) ||
    audioSettings.preferences.muted
  )
    return
  const controller = new AbortController()
  audioLoad = controller
  try {
    const handle = await protectedAudio(
      props.playback.job.save_id,
      asset.asset_id,
      controller.signal,
    )
    if (controller.signal.aborted) {
      handle.dispose()
      return
    }
    releaseAudioUrl = handle.dispose
    audioUrl.value = handle.url
  } catch (error) {
    if (controller.signal.aborted) return
    audioFailed.value = true
    reportExpired(error)
  }
}

function playAudio() {
  if (!audio.value || !audioUrl.value || audioPlaying.value || resources.signal.aborted) return
  audio.value.volume = audioSettings.preferences.volumes.sfx
  audioPlaying.value = true
  releaseAudio = playMedia(audio.value, audioUrl.value, resources.signal, stopAudio, () => {
    stopAudio()
    audioFailed.value = true
  })
}

function showStill() {
  if (resources.signal.aborted) return
  still.value = true
  releaseVideo?.()
  stopAudio()
  preparePoster()
  if (props.media.audioInStill) void prepareAudio()
}

function clearPoster() {
  posterLoad?.abort()
  posterLoad = undefined
  releasePoster?.()
  releasePoster = undefined
  posterUrl.value = ''
}

function preparePoster() {
  clearPoster()
  const asset = props.media.poster
  if (!asset) return
  const controller = new AbortController()
  posterLoad = controller
  void protectedImage(props.playback.job.save_id, asset.asset_id, controller.signal)
    .then((handle) => {
      if (controller.signal.aborted) handle.dispose()
      else {
        releasePoster = handle.dispose
        posterUrl.value = handle.url
      }
    })
    .catch((error: unknown) => {
      if (!controller.signal.aborted) reportExpired(error)
    })
}

function release() {
  resources.abort()
  stopAudio()
  clearPoster()
}

function finish(outcome: 'completed' | 'skipped' | 'failed') {
  if (resources.signal.aborted) return
  release()
  emit('finish', props.playback, outcome)
}

watch(
  () => props.staticMode,
  (active) => {
    if (active && !still.value) showStill()
  },
)
watch(
  () => audioSettings.preferences.muted,
  (muted) => {
    if (muted) stopAudio()
    else if (!audioFailed.value) void prepareAudio()
  },
)
watch(
  () => audioSettings.preferences.volumes.sfx,
  (volume) => {
    if (audio.value) audio.value.volume = volume
  },
)
watch(
  () => props.media.audio?.asset_id,
  () => {
    stopAudio()
    audioFailed.value = false
    void prepareAudio()
  },
)
watch(
  () => props.media.poster?.asset_id,
  () => {
    if (still.value && !resources.signal.aborted) preparePoster()
  },
)
onMounted(() => {
  if (props.playback.signal.aborted || resources.signal.aborted) return
  props.playback.signal.addEventListener('abort', release, { once: true })
  if (still.value) showStill()
  else if (video.value && props.media.video) {
    const preferred = props.media.video
    const webm = props.media.compatVideo
    const source =
      webm && !video.value.canPlayType('video/mp4; codecs="avc1.64001f"') ? webm : preferred
    releaseVideo = playMedia(
      video.value,
      source,
      resources.signal,
      () => finish('completed'),
      () => {
        videoFailed.value = true
        showStill()
      },
    )
    void prepareAudio()
  }
})
onBeforeUnmount(() => {
  props.playback.signal.removeEventListener('abort', release)
  release()
})
</script>

<template>
  <section
    class="cutscene resource-panel"
    aria-label="剧情演出"
    :data-cutscene="playback.job.cue_id"
    :data-shot="playback.job.shot_id ?? playback.job.cue_id"
  >
    <h2>{{ media.title }}</h2>
    <video
      v-if="!still"
      ref="video"
      preload="none"
      muted
      playsinline
      :aria-label="media.title"
      @timeupdate="updateCaption"
      @seeking="updateCaption"
    />
    <img
      v-else
      :src="posterUrl || media.still"
      :alt="media.altText ?? media.title + '的静态画面'"
      @error="clearPoster"
    />
    <audio ref="audio" preload="none" />
    <p
      v-if="audioSettings.subtitles.visible"
      role="status"
      :style="{ fontSize: audioSettings.subtitles.size + 'px' }"
      data-cutscene-caption
    >
      {{ caption }}
    </p>
    <p v-else-if="still">{{ media.text }}</p>
    <p v-if="videoFailed" role="status">视频暂不可用，已显示静态画面。</p>
    <p v-if="audioFailed" role="status">演出声音暂不可用。</p>
    <button
      v-if="audioUrl && !audioSettings.preferences.muted"
      :disabled="audioPlaying"
      type="button"
      @click="playAudio"
    >
      播放演出声音
    </button>
    <button type="button" @click="finish(videoFailed ? 'failed' : 'skipped')">
      {{ still ? '继续游戏' : '跳过演出' }}
    </button>
  </section>
</template>

<style scoped>
.cutscene {
  margin-block: 1rem;
}
video,
img {
  display: block;
  width: 100%;
  max-height: 18rem;
  object-fit: contain;
  background: #0c1e2b;
}
.cutscene button {
  min-height: 44px;
  margin-inline-end: 0.5rem;
}
</style>
