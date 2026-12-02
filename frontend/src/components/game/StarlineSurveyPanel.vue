<script setup lang="ts">
import type { StarlineSurvey, SurveyCommand } from '../../types/game'

const props = defineProps<{
  survey: StarlineSurvey
  disabled: boolean
  sceneId?: string
}>()
const emit = defineEmits<{ command: [kind: SurveyCommand, choice?: string | null] }>()
const can = (command: SurveyCommand) => props.survey.commands.includes(command)
const phases: Record<StarlineSurvey['phase'], string> = {
  no_batch: '等待开启测量批次。',
  collecting: '正在收集当前批次的双参照读数。',
  ready_to_verify: '两份读数齐备，等待复核。',
  verified: '定位已复核，等待列车端发布。',
  published: '施工位置已公开，等待站台端安装。',
  installed: '导轨已安装，回声闸已锁定。',
}
</script>

<template>
  <section class="resource-panel survey-panel" aria-labelledby="survey-heading">
    <h2 id="survey-heading">断轨定位</h2>
    <div role="status">
      <p>{{ phases[survey.phase] }}</p>
      <p v-if="survey.segment">施工位置 · {{ survey.segment }}</p>
      <p v-else-if="!survey.ready">等待回声复核与当前勘测条件。请核对东闸、挡片、声呐和引擎。</p>
      <p v-if="survey.phase === 'installed' && sceneId === 'boarding'">
        导轨已经装好。列车端请切换能源并确认灯号，站台端再按自己的记录选择轨道。
      </p>
      <p v-else-if="survey.phase === 'installed' && sceneId === 'decision'">
        列车已经进站。请双方各自选择结局，一致后这段旅程才会完成。
      </p>
      <p v-else-if="survey.phase === 'installed'">定位已经完成。请查看当前场景和共同回顾。</p>
      <p v-if="survey.phase === 'collecting'">
        近测{{ survey.near_done ? '已完成' : '待完成' }} · 站台参照{{
          survey.reference_set ? '可用' : '待设置'
        }}
        · 远测{{ survey.far_done ? '已完成' : '待完成' }}
      </p>
    </div>

    <template v-if="survey.role === 'a'">
      <p v-if="survey.maintenance_map">{{ survey.maintenance_map }}</p>
      <ul v-if="can('mark_track_reference')">
        <li v-for="marker in survey.markers" :key="marker.key">
          <button
            type="button"
            :disabled="disabled || marker.key === survey.selected_marker"
            :aria-pressed="marker.key === survey.selected_marker"
            @click="emit('command', 'mark_track_reference', marker.key)"
          >
            {{ marker.label }}
          </button>
          <span>{{ marker.detail }}</span>
        </li>
      </ul>
      <button
        v-if="can('mark_track_reference') && survey.selected_marker"
        type="button"
        :disabled="disabled"
        @click="emit('command', 'mark_track_reference', null)"
      >
        撤销参照
      </button>
      <button
        v-if="can('install_rail')"
        type="button"
        :disabled="disabled"
        @click="emit('command', 'install_rail')"
      >
        安装已发布导轨
      </button>
    </template>

    <template v-else>
      <p v-if="survey.batch_id">当前测量批次 · {{ survey.batch_id.slice(0, 8) }}</p>
      <p v-if="survey.phase === 'collecting' && survey.near_done && !survey.reference_set">
        近测已保存。请站台端标记桥侧参照，再取远测。
      </p>
      <p v-if="survey.batch_id">重开会清除本批读数，需要重新采样。</p>
      <p v-if="survey.near">近端候选 · {{ survey.near.segments.join('、') }}</p>
      <p v-if="survey.far">远端候选 · {{ survey.far.segments.join('、') }}</p>
      <div class="survey-controls">
        <button
          v-if="can('start_track_survey')"
          type="button"
          :disabled="disabled"
          @click="emit('command', 'start_track_survey')"
        >
          {{ survey.batch_id ? '重开测量批次' : '开启测量批次' }}
        </button>
        <template v-if="can('take_track_sample')">
          <button
            v-for="option in [...survey.near_options, ...survey.far_options]"
            :key="option.key"
            type="button"
            :disabled="disabled"
            @click="emit('command', 'take_track_sample', option.key)"
          >
            {{ option.label }}
          </button>
        </template>
        <button
          v-if="can('verify_track_samples')"
          type="button"
          :disabled="disabled"
          @click="emit('command', 'verify_track_samples')"
        >
          复核双参照
        </button>
        <button
          v-if="can('scan_track')"
          type="button"
          :disabled="disabled"
          @click="emit('command', 'scan_track')"
        >
          发布施工位置
        </button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.survey-panel {
  margin-block: 1rem;
}
.survey-panel ul {
  padding-inline-start: 1rem;
}
.survey-panel li {
  margin-block: 0.5rem;
}
.survey-panel li span {
  display: inline-block;
  margin-inline: 0.4rem;
}
.survey-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.survey-panel button {
  min-height: 2.75rem;
}
</style>
