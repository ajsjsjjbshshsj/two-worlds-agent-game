<script setup lang="ts">
import {
  defineAsyncComponent,
  nextTick,
  watch,
  inject,
  ref,
  onBeforeUnmount,
  onMounted,
  type Ref,
} from 'vue'
import { useRoute, RouterLink, onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import SpaceShell from '../components/SpaceShell.vue'
import SceneRenderer from '../components/game/SceneRenderer.vue'
import AudioControls from '../components/game/AudioControls.vue'
import ActionPanel from '../components/game/ActionPanel.vue'
import Device from '../components/game/Device.vue'
import SignalPanel from '../components/game/SignalPanel.vue'
import TidePanel from '../components/game/TidePanel.vue'
import StarlineEchoPanel from '../components/game/StarlineEchoPanel.vue'
import StarlineSurveyPanel from '../components/game/StarlineSurveyPanel.vue'
import GameSectionTabs, { type GameSection } from '../components/game/GameSectionTabs.vue'
import NpcDrawer from '../components/game/NpcDrawer.vue'
import { allowStationDownload, type SceneNavigator } from '../3d/core/quality'
import { useGameStore } from '../stores/game'
import { useIdentityStore } from '../stores/identity'
import { roleName, sceneLabel, storyTitle } from '../components/game/story-labels'
const demo = import.meta.env.VITE_DEMO_MODE === 'true'
const GameCutscenes = defineAsyncComponent(() => import('../3d/cutscenes/GameCutscenes.vue'))
const StationPreview =
  import.meta.env.DEV || import.meta.env.VITE_STARLINE_3D === '1'
    ? defineAsyncComponent(() => import('../3d/StationPreview.vue'))
    : null
const route = useRoute(),
  game = useGameStore(),
  identity = useIdentityStore()
const offline = inject<Ref<boolean>>('twoworlds-offline', ref(navigator.onLine === false))
const connection = (navigator as SceneNavigator).connection
const allow3d = ref(allowStationDownload(connection))
const update3d = () => (allow3d.value = allowStationDownload(connection))
const activeSection = ref<GameSection>('actions')
watch(
  () => game.snapshot?.completed,
  (completed) => {
    if (completed) activeSection.value = 'journal'
  },
)
const mobile = () => window.matchMedia?.('(max-width: 760px)').matches
async function withFeedback(submit: () => unknown) {
  const id = game.snapshot?.id
  await submit()
  if (mobile() && id && game.snapshot?.id === id) {
    await nextTick()
    document.getElementById('game-status')?.scrollIntoView({ block: 'start' })
  }
}
const syncLabels = {
  idle: '',
  connecting: '正在同步最新进度…',
  live: '',
  http: '实时连接正在恢复，当前进度由 HTTP 更新。',
  offline: '实时连接已中断，正在等待重新同步。',
  paused: '页面在后台，已暂停同步。',
  blocked: '当前会话无法同步此存档。',
}
watch(
  () => route.params.saveId,
  (id) => {
    activeSection.value = 'actions'
    if (typeof id === 'string') void game.open(id)
  },
  { immediate: true },
)
const allowLeave = () =>
  !!game.persisted ||
  (!game.pending && !game.busy) ||
  window.confirm('操作结果仍待确认。离开会丢失本页请求记录，建议先确认原请求。仍要离开吗？')
onBeforeRouteLeave(allowLeave)
onBeforeRouteUpdate(allowLeave)
function warnUnload(event: BeforeUnloadEvent) {
  if (!game.persisted && (game.pending || game.busy)) {
    event.preventDefault()
    event.returnValue = true
  }
}
onMounted(() => {
  window.addEventListener('beforeunload', warnUnload)
  connection?.addEventListener('change', update3d)
})
onBeforeUnmount(() => {
  connection?.removeEventListener('change', update3d)
  window.removeEventListener('beforeunload', warnUnload)
  game.reset()
})
async function focusDevice(id: string) {
  activeSection.value = 'devices'
  await nextTick()
  const target = document.getElementById('device-' + id)
  target?.focus()
  target?.scrollIntoView({ block: 'nearest', behavior: 'instant' })
}
function resubmitOriginal() {
  if (
    window.confirm(
      '尚未查到回执。重新提交会沿用原 UUID 和参数，原操作未执行时可能执行一次。继续吗？',
    )
  )
    void game.resubmit()
}
function discardOriginal() {
  if (window.confirm('只清除本机核对记录，服务器可能已执行原操作。确定停止核对吗？'))
    game.discardPending()
}
</script>
<template>
  <SpaceShell
    ><p class="eyebrow">两个世界，彼此回响</p>
    <h1>我的世界</h1>
    <nav v-if="game.snapshot" class="game-jumps" aria-label="游戏分区">
      <a href="#game-scene">场景</a><a href="#game-status">进度与回执</a>
      <a v-if="!game.snapshot.completed" href="#pane-actions" @click="activeSection = 'actions'"
        >行动</a
      >
      <a href="#game-information" @click="activeSection = 'devices'">设备与线索</a
      ><a href="#game-audio">声音与字幕</a>
    </nav>
    <section id="game-status" tabindex="-1" aria-label="同步与待确认操作">
      <p v-if="game.loading" role="status">正在读取个人快照…</p>
      <p v-if="syncLabels[game.realtime]" role="status">{{ syncLabels[game.realtime] }}</p>
      <p v-if="game.error" class="error" role="alert">{{ game.error }}</p>
      <p v-if="game.pendingNotice" role="status">{{ game.pendingNotice }}</p>
      <button
        class="small-action"
        v-if="game.realtime !== 'blocked'"
        :disabled="offline || game.busy || game.loading"
        @click="game.open(String(route.params.saveId))"
      >
        重新读取 / 获取搭档进度</button
      ><button
        v-if="game.pending"
        class="secondary"
        :disabled="
          offline ||
          game.busy ||
          game.pendingState === 'checking' ||
          (!game.recovered && !game.canAct)
        "
        @click="game.retry"
      >
        {{ game.recovered ? '查询原操作回执' : '手动确认原请求（相同 UUID 与参数）' }}</button
      ><button
        v-if="game.canResubmit"
        class="secondary"
        :disabled="offline || game.busy || !game.canAct"
        @click="resubmitOriginal"
      >
        使用原 UUID 重新提交 {{ game.pending?.kind }}</button
      ><button
        v-if="game.pending && game.persisted"
        class="secondary"
        :disabled="game.busy || game.pendingState === 'checking'"
        @click="discardOriginal"
      >
        清除本机待确认记录
      </button>
    </section>
    <GameCutscenes
      :snapshot="
        identity.authenticated && game.snapshot?.id === route.params.saveId ? game.snapshot : null
      "
      :session-generation="identity.sessionGeneration"
      :ready="!offline && (game.realtime === 'live' || (game.realtime === 'http' && game.canAct))"
      @session-expired="identity.expireSession" />
    <template v-if="game.snapshot"
      ><section
        data-test="save-entry"
        :data-script="game.snapshot.script_id"
        :data-role="game.snapshot.role"
        :data-scene="game.snapshot.scene_id"
        :data-version="game.snapshot.version"
        :data-content-version="game.snapshot.script_version"
      >
        <p>
          {{ storyTitle(game.snapshot.script_id) }} ·
          {{ roleName(game.snapshot.script_id, game.snapshot.role) }} ·
          {{ sceneLabel(game.snapshot.script_id, game.snapshot.scene_id) }} · 第
          {{ game.snapshot.version }} 步
        </p>
        <p class="notice">
          {{ game.snapshot.completed ? '已完成，共同结局已确认' : '仅在服务端确认后改变世界' }}
          <template v-if="demo">
            · T11.2 原型 · 支持音频与字幕，正式素材与完整演出待后续。</template
          >
        </p>
        <RouterLink class="action-link" :to="'/pairs/' + game.snapshot.pair_id + '/library'"
          >返回书架 →</RouterLink
        >
      </section>
      <StationPreview
        v-if="
          StationPreview &&
          allow3d &&
          route.query.preview === '3d' &&
          game.snapshot.script_id === 'starline'
        "
        :key="
          [
            identity.sessionGeneration,
            game.snapshot.id,
            game.snapshot.role,
            game.snapshot.script_version,
          ].join('/')
        "
        :snapshot="game.snapshot"
        :connected="game.realtime === 'live' || game.realtime === 'http'"
        @focus-device="focusDevice"
      />
      <div class="game-sticky-scene">
        <SceneRenderer
          id="game-scene"
          tabindex="-1"
          :snapshot="game.snapshot"
          :session-generation="identity.sessionGeneration"
          @session-expired="identity.expireSession"
          @focus-device="focusDevice"
        />
      </div>
      <GameSectionTabs :active="activeSection" @select="activeSection = $event" />
      <div class="game-columns" :data-mobile-pane="activeSection">
        <div id="pane-actions" class="game-pane game-action-pane" tabindex="-1">
          <SignalPanel
            v-if="game.snapshot.personal.lighthouse_signal"
            :signal="game.snapshot.personal.lighthouse_signal"
            :role="game.snapshot.role"
            :disabled="offline || !game.canAct || game.busy || game.loading || !!game.pending"
            @command="(...args) => withFeedback(() => game.submitSignal(...args))"
          />
          <TidePanel
            v-if="game.snapshot.personal.lighthouse_tide"
            :tide="game.snapshot.personal.lighthouse_tide"
            :role="game.snapshot.role"
            :disabled="offline || !game.canAct || game.busy || game.loading || !!game.pending"
            @command="(command, args) => withFeedback(() => game.submitTide(command, args))"
          />
          <StarlineEchoPanel
            v-if="game.snapshot.personal.starline_echo"
            :echo="game.snapshot.personal.starline_echo"
            :disabled="offline || !game.canAct || game.busy || game.loading || !!game.pending"
            @command="(command, args) => withFeedback(() => game.submitEcho(command, args))"
          />
          <StarlineSurveyPanel
            v-if="game.snapshot.personal.starline_survey"
            :survey="game.snapshot.personal.starline_survey"
            :scene-id="game.snapshot.scene_id"
            :disabled="offline || !game.canAct || game.busy || game.loading || !!game.pending"
            @command="(command, args) => withFeedback(() => game.submitSurvey(command, args))"
          />
          <section
            v-if="
              game.snapshot.personal.observations.some((entry) => entry.topic === 'approach_signal')
            "
            class="resource-panel"
            aria-label="站台核对与接车"
          >
            <h2>站台核对与接车</h2>
            <p
              v-for="entry in game.snapshot.personal.observations.filter((item) =>
                item.topic.startsWith('approach_'),
              )"
              :key="entry.topic"
            >
              {{ entry.text }}
            </p>
          </section>

          <ActionPanel
            :clues="game.snapshot.personal.clues"
            id="game-actions"
            tabindex="-1"
            v-if="!game.snapshot.completed"
            :actions="game.snapshot.available_actions"
            :busy="game.busy"
            :disabled="offline || !game.canAct || game.busy || game.loading || !!game.pending"
            @command="(command, args) => withFeedback(() => game.submit(command, args))"
          />
        </div>
        <div id="game-information" tabindex="-1" class="game-information">
          <section id="pane-devices" class="resource-panel game-pane">
            <h2>我的设备</h2>
            <Device
              v-for="(fields, id) in game.snapshot.personal.devices"
              :key="id"
              :id="String(id)"
              :fields="fields"
            />
            <h2>当前观察</h2>
            <p v-for="o in game.snapshot.personal.observations" :key="o.topic">{{ o.text }}</p>
          </section>
          <section id="pane-clues" class="resource-panel game-pane">
            <h2>我的私人线索</h2>
            <p v-if="!game.snapshot.personal.clues.length">尚未发现私人线索。</p>
            <p v-for="c in game.snapshot.personal.clues" :key="c.id">{{ c.text }}</p>
            <h2>已公开线索</h2>
            <p v-for="c in game.snapshot.public.clues" :key="c.id">{{ c.text }}</p>
          </section>
          <section id="pane-journal" class="resource-panel game-pane">
            <h2>共同事件</h2>
            <p v-for="e in game.snapshot.public.events" :key="e.ordinal">{{ e.text }}</p>
            <h2 v-if="game.snapshot.completed">共同回顾</h2>
            <p>{{ game.snapshot.public.recap.summary }}</p>
            <NpcDrawer
              v-if="game.snapshot.personal.npc"
              :key="
                [
                  identity.sessionGeneration,
                  game.snapshot.id,
                  game.snapshot.role,
                  game.snapshot.scene_id,
                ].join('/')
              "
              :npc="game.snapshot.personal.npc"
              :dialogue="game.snapshot.personal.dialogue"
              :disabled="offline || !game.canAct || game.busy || game.loading || !!game.pending"
              @question="(question) => withFeedback(() => game.submitTalk(question))"
            />
          </section>
        </div>
      </div>
      <AudioControls
        id="game-audio"
        tabindex="-1"
        :snapshot="game.snapshot"
        :session-generation="identity.sessionGeneration"
        @session-expired="identity.expireSession"
      /> </template
  ></SpaceShell>
</template>
