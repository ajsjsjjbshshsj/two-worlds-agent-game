<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import SpaceShell from '../components/SpaceShell.vue'
import InvitePanel from '../components/InvitePanel.vue'
import { usePairsStore } from '../stores/pairs'
import { useIdentityStore } from '../stores/identity'
const pairs = usePairsStore(),
  route = useRoute()
const pair = computed(() => pairs.pairs.find((p) => p.id === route.params.pairId))
const identity = useIdentityStore()
watch(
  [() => route.params.pairId, () => identity.sessionGeneration],
  ([id]) => {
    if (!pairs.takeConfirmedEntry(String(id))) void pairs.load()
  },
  { immediate: true },
)
const foreground = ref(!document.hidden)
function visibilityChanged() {
  foreground.value = !document.hidden
}
onMounted(() => document.addEventListener('visibilitychange', visibilityChanged))
onBeforeUnmount(() => document.removeEventListener('visibilitychange', visibilityChanged))
watch(
  () =>
    foreground.value && pair.value?.role === 'a' && pair.value.member_count === 1
      ? pair.value.id
      : null,
  (id, _, cleanup) => {
    if (!id) return
    let stopped = false,
      delay = 2000
    let timer = window.setTimeout(check, delay)
    cleanup(() => {
      stopped = true
      window.clearTimeout(timer)
    })
    async function check() {
      if (!pairs.busy && !pairs.loading)
        delay = (await pairs.load()) ? 2000 : Math.min(delay * 2, 16000)
      if (!stopped) timer = window.setTimeout(check, delay)
    }
  },
  { immediate: true },
)
</script>
<template>
  <SpaceShell>
    <RouterLink class="back-link" to="/pairs">← 我的房间</RouterLink>
    <div class="page-heading">
      <div>
        <p class="eyebrow">两个席位，一段共同旅程</p>
        <h1>双人空间</h1>
      </div>
      <button class="small-action" :disabled="pairs.loading || pairs.busy" @click="pairs.load">
        刷新成员状态
      </button>
    </div>
    <p v-if="pairs.error" class="error" role="alert">{{ pairs.error.message }}</p>
    <p v-if="pairs.notice" class="notice" role="status">{{ pairs.notice }}</p>
    <p v-if="pairs.loading && !pair" role="status">正在读取房间…</p>
    <template v-if="pair"
      ><div class="room-actions">
        <section class="resource-panel">
          <p class="identifier">{{ pair.id }}</p>
          <h2>{{ pair.member_count === 1 ? '等待搭档加入' : '双方已就位' }}</h2>
          <div class="seat-mark" aria-hidden="true">
            <span>A</span><span :class="{ occupied: pair.member_count === 2 }">B</span>
          </div>
          <p>你的角色 {{ pair.role.toUpperCase() }} · {{ pair.member_count }} / 2 人已加入</p>
          <p class="help">
            {{
              pair.member_count === 1 ? '等待期间自动检查搭档是否加入。' : '两位成员均已加入房间。'
            }}成员数表示房间席位，与在线状态无关。
          </p>
          <RouterLink class="action-link" :to="'/pairs/' + pair.id + '/library'"
            >进入剧本书架 →</RouterLink
          >
        </section>
        <InvitePanel v-if="pair.role === 'a' && pair.member_count === 1" :pair-id="pair.id" />
        <section v-else class="resource-panel">
          <h2>为你们保留的位置</h2>
          <p>角色由房间成员关系确定，不能在此互换。每个故事的进度都独立保存在这个房间。</p>
        </section>
      </div></template
    >
    <p v-else-if="!pairs.loading && !pairs.error" class="empty-state" role="status">
      房间不存在或你无权访问。请返回自己的房间列表。
    </p>
  </SpaceShell>
</template>
