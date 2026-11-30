<script setup lang="ts">
import { ref, onBeforeUnmount } from 'vue'
defineProps<{ src: string }>()
const emit = defineEmits<{ finished: [reason: 'ended' | 'skipped' | 'unavailable'] }>()
const video = ref<HTMLVideoElement>()
const active = ref(false)
const unavailable = ref(false)
let attempt = 0
function finish(reason: 'ended' | 'skipped' | 'unavailable') {
  if (!active.value) return
  attempt++
  video.value?.pause()
  active.value = false
  unavailable.value = reason === 'unavailable'
  emit('finished', reason)
}
async function play() {
  if (!video.value || active.value) return
  active.value = true
  unavailable.value = false
  const id = ++attempt
  try {
    video.value.currentTime = 0
    await video.value.play()
  } catch {
    if (id === attempt) finish('unavailable')
  }
}
onBeforeUnmount(() => {
  attempt++
  video.value?.pause()
})
</script>
<template>
  <video
    ref="video"
    v-show="active"
    :src="src"
    preload="none"
    muted
    playsinline
    aria-label="轨道剪影镜头样片"
    @ended="finish('ended')"
    @error="finish('unavailable')"
  />
  <button v-if="!active" type="button" @click="play">播放轨道镜头样片</button>
  <button v-else type="button" @click="finish('skipped')">跳过样片</button>
  <p v-if="unavailable" role="status">当前浏览器无法播放样片，可继续操作设备。</p>
</template>
<style scoped>
video {
  width: 100%;
  max-height: 16rem;
  background: #152638;
}
</style>
