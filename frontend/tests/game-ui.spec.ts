import { mount, flushPromises } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import SceneRenderer from '../src/components/game/SceneRenderer.vue'
import ActionPanel from '../src/components/game/ActionPanel.vue'
import TidePanel from '../src/components/game/TidePanel.vue'
import StarlineEchoPanel from '../src/components/game/StarlineEchoPanel.vue'
import StarlineSurveyPanel from '../src/components/game/StarlineSurveyPanel.vue'
import { parseGame } from '../src/types/game'
import { protectedImage } from '../src/services/media'
import { canPersistCommand } from '../src/services/pending'
import { game } from './game-fixture'
afterEach(() => vi.unstubAllGlobals())
it('failed protected image retains readable alternative and playable controls', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('', { status: 404 })))
  const s = parseGame({
    ...game(),
    presentation: {
      background: { asset_id: 'asset_one', kind: 'image', alt_text: 'TEST-ONLY', transcript: null },
      cues: [],
    },
  })
  const w = mount(SceneRenderer, { props: { snapshot: s, sessionGeneration: 1 } })
  await flushPromises()
  expect(w.text()).toContain('图片暂不可用')
  expect(w.find('svg').exists()).toBe(true)
  w.unmount()
})
it('unmount with an active object URL revokes it', async () => {
  vi.stubGlobal(
    'URL',
    class extends URL {
      static createObjectURL = vi.fn(() => 'blob:ACTIVE')
      static revokeObjectURL = vi.fn()
    },
  )
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(new Response('image', { headers: { 'Content-Type': 'image/png' } })),
  )
  const s = parseGame({
    ...game(),
    presentation: {
      background: { asset_id: 'asset_one', kind: 'image', alt_text: 'TEST-ONLY', transcript: null },
      cues: [],
    },
  })
  const w = mount(SceneRenderer, { props: { snapshot: s, sessionGeneration: 1 } })
  await flushPromises()
  w.unmount()
  expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:ACTIVE')
})
it('uses visible devices only and changes confirmed beam angle with snapshot', async () => {
  const a = parseGame(game())
  const w = mount(SceneRenderer, { props: { snapshot: a } })
  expect(w.text()).toContain('发射器')
  expect(w.text()).toContain('光型：稳定')
  expect(w.text()).not.toContain('emitter')
  expect(w.text()).not.toContain('power_panel')
  await w.setProps({
    snapshot: parseGame({
      ...game(),
      role: 'b',
      personal: {
        ...game().personal,
        devices: { power_panel: { engine: true, sonar: false, lamp: true } },
      },
    }),
  })
  expect(w.text()).not.toContain('发射器')
  expect(w.text()).not.toContain('power_panel')
  expect(w.text()).toContain('能源面板')
  expect(w.find('svg').attributes('aria-label')).toContain('场景画面')
  w.unmount()
})
it('dynamic typed actions submit only user parameters and keyboard-native controls', async () => {
  const w = mount(ActionPanel, {
    props: { actions: parseGame(game()).available_actions, disabled: false },
  })
  await w.get('select[name=angle]').setValue('1')
  await w.get('select[name=pattern]').setValue('1')
  await w.get('form').trigger('submit')
  expect(w.emitted('command')?.[0]).toEqual(['adjust', { angle: 90, pattern: 'pulse' }])
  w.unmount()
})
it('submits the authorized train permit with a Chinese label and journals only structured references', async () => {
  const permit = '586bee3e-895e-540f-bdc9-845b74ea383a'
  const w = mount(ActionPanel, {
    props: {
      actions: [
        {
          id: 'dispatch_train',
          kind: 'dispatch_train',
          parameters: [
            { id: 'permit_id', value_type: 'string', choices: [permit], max_length: 36 },
          ],
        },
      ],
      disabled: false,
    },
  })
  expect(w.get('option').text()).toBe('本人当前的接近许可')
  expect(w.text()).not.toContain(permit)
  await w.get('form').trigger('submit')
  expect(w.emitted('command')?.[0]).toEqual(['dispatch_train', { permit_id: permit }])
  expect(canPersistCommand({ kind: 'dispatch_train', args: { permit_id: permit } })).toBe(true)
  expect(canPersistCommand({ kind: 'dispatch_train', args: {} })).toBe(true)
  expect(canPersistCommand({ kind: 'dispatch_train', args: { permit_id: 'untrusted text' } })).toBe(
    false,
  )
  expect(
    canPersistCommand({ kind: 'dispatch_train', args: { permit_id: permit, note: 'private' } }),
  ).toBe(false)
  w.unmount()
})
it('accepts the public station crosscheck milestone in a fresh save snapshot', () => {
  const milestone = {
    version: 1,
    ordinal: 1,
    kind: 'station_signal_crosschecked',
    subject_id: 'station_signal_crosschecked',
    text: '站台已完成信号交叉核对。',
  }
  const base = game()
  expect(
    parseGame({
      ...base,
      script_id: 'starline',
      scene_id: 'boarding',
      public: { ...base.public, recap: { ...base.public.recap, milestones: [milestone] } },
    }).public.recap.milestones,
  ).toEqual([milestone])
})
it('supports booleans, integers and bounded free text without guessed answers', async () => {
  const w = mount(ActionPanel, {
    props: {
      actions: [
        {
          id: 'test',
          kind: 'test',
          parameters: [
            { id: 'enabled', value_type: 'boolean', choices: [], max_length: null },
            { id: 'count', value_type: 'integer', choices: [], max_length: null },
            { id: 'note', value_type: 'string', choices: [], max_length: 3 },
          ],
        },
      ],
      disabled: false,
    },
  })
  await w.get('input[name=enabled]').setValue(true)
  await w.get('input[name=count]').setValue('2')
  await w.get('input[name=note]').setValue('ok')
  await w.get('form').trigger('submit')
  expect(w.emitted('command')?.[0]).toEqual(['test', { enabled: true, count: 2, note: 'ok' }])
  w.unmount()
})
it('fetches image with Cookie and no-store and owns object URL cleanup', async () => {
  const fetch = vi.fn().mockResolvedValue(
    new Response(new Blob(['image'], { type: 'image/png' }), {
      headers: { 'Content-Type': 'image/png' },
    }),
  )
  vi.stubGlobal('fetch', fetch)
  vi.stubGlobal(
    'URL',
    class extends URL {
      static createObjectURL = vi.fn(() => 'blob:TEST')
      static revokeObjectURL = vi.fn()
    },
  )
  const result = await protectedImage('save_one', 'asset_one', new AbortController().signal)
  expect(fetch.mock.calls[0]![1]).toMatchObject({ cache: 'no-store', credentials: 'include' })
  expect(new Headers(fetch.mock.calls[0]![1].headers).get('Authorization')).toBeNull()
  result.dispose()
  expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:TEST')
})
it('scene revokes images on snapshot change and unmount; failure leaves readable fallback', async () => {
  const create = vi.fn(() => 'blob:TEST'),
    revoke = vi.fn()
  vi.stubGlobal(
    'URL',
    class extends URL {
      static createObjectURL = create
      static revokeObjectURL = revoke
    },
  )
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(
      new Response(new Blob(['image'], { type: 'image/png' }), {
        headers: { 'Content-Type': 'image/png' },
      }),
    ),
  )
  const s = parseGame({
    ...game(),
    presentation: {
      background: {
        asset_id: 'asset_one',
        kind: 'image',
        alt_text: 'TEST-ONLY 场景替代文字',
        transcript: null,
      },
      cues: [],
    },
  })
  const w = mount(SceneRenderer, { props: { snapshot: s, sessionGeneration: 1 } })
  await flushPromises()
  expect(w.find('img').attributes('src')).toBe('blob:TEST')
  await w.setProps({ snapshot: parseGame(game()) })
  expect(revoke).toHaveBeenCalled()
  w.unmount()
})

it('a private image 401 invalidates only the session generation that requested it', async () => {
  const fetch = vi.fn().mockResolvedValue(new Response('', { status: 401 }))
  vi.stubGlobal('fetch', fetch)
  const snapshot = parseGame({
    ...game(),
    presentation: {
      background: { asset_id: 'asset_one', kind: 'image', alt_text: 'TEST-ONLY', transcript: null },
      cues: [],
    },
  })
  const w = mount(SceneRenderer, { props: { snapshot, sessionGeneration: 7 } })
  await flushPromises()
  expect(w.emitted('sessionExpired')).toEqual([[7]])
  expect(w.find('img').exists()).toBe(false)
  w.unmount()
})

it('a 401 from an old image request cannot expire the new session', async () => {
  let resolve!: (value: Response) => void
  const fetch = vi
    .fn()
    .mockReturnValueOnce(
      new Promise<Response>((done) => {
        resolve = done
      }),
    )
    .mockResolvedValueOnce(new Response('', { status: 404 }))
  vi.stubGlobal('fetch', fetch)
  const snapshot = parseGame({
    ...game(),
    presentation: {
      background: { asset_id: 'asset_one', kind: 'image', alt_text: 'TEST-ONLY', transcript: null },
      cues: [],
    },
  })
  const w = mount(SceneRenderer, { props: { snapshot, sessionGeneration: 7 } })
  await w.setProps({ sessionGeneration: 8 })
  expect(fetch.mock.calls[0]![1].signal.aborted).toBe(true)
  resolve(new Response('', { status: 401 }))
  await flushPromises()
  expect(w.emitted('sessionExpired')).toBeUndefined()
  w.unmount()
})

const observerTide = {
  phase: 'ready_for_rescan',
  commands: ['verify_tide_sweep'],
  powered: true,
  calibrated: true,
  stale: false,
  status: '能源路由到灯塔。负载平稳。',
  reading_id: null,
  range_id: '0a1dd09f-f76f-506d-958c-61da50fd4f5f',
  scan_id: '351a4bea-b99d-5ba9-b73c-bf2d130d82ee',
  scan: '我的沿岸测量',
  verification_id: null,
} as const

function observerSnapshot(tide: Record<string, unknown> = observerTide) {
  const save = game()
  return { ...save, role: 'b', personal: { ...save.personal, lighthouse_tide: tide } }
}

it('rejects partner tide records, partner actions and invalid proof identifiers', () => {
  const own = parseGame(observerSnapshot()).personal.lighthouse_tide
  expect(own?.scan).toBe('我的沿岸测量')
  for (const unauthorized of [
    { ...observerTide, reading: '搭档潮刻' },
    { ...observerTide, commands: ['submit_tide_range'] },
    { ...observerTide, verification_id: 'middle' },
  ]) {
    expect(() => parseGame(observerSnapshot(unauthorized))).toThrow()
  }
  expect(() => parseGame({ ...observerSnapshot(), role: 'a' })).toThrow()
})

it('offers the server-authorized rescan and removes it when power is lost', async () => {
  const ready = parseGame(observerSnapshot()).personal.lighthouse_tide!
  const w = mount(TidePanel, { props: { tide: ready, role: 'b', disabled: false } })
  await w.get('button').trigger('click')
  expect(w.emitted('command')).toEqual([['verify_tide_sweep']])
  const cut = parseGame(
    observerSnapshot({
      ...observerTide,
      phase: 'wait_power',
      powered: false,
      stale: true,
      scan_id: null,
      scan: undefined,
      commands: [],
    }),
  ).personal.lighthouse_tide!
  await w.setProps({ tide: cut })
  expect(w.find('button').exists()).toBe(false)
  expect(w.text()).toContain('恢复供电后，请重新扫描')
  expect(w.text()).not.toContain('我的沿岸测量')
  w.unmount()
})

const echoStation = {
  role: 'a',
  verified: false,
  commands: ['set_echo_baffle'],
  position: 'stowed',
  options: [
    { position: 'stowed', label: '收起' },
    { position: 'angled', label: '转动' },
  ],
  maintenance_hint: '本人检修记录',
}
const echoTrain = {
  role: 'b',
  verified: false,
  commands: ['capture_echo_profile'],
  shape: 'reflection',
  samples: [5, 25, 50, 65, 66, 45, 35, 15, 7],
  readout: '宽散反射，暂时无法复核',
}
function echoSnapshot(role: 'a' | 'b', starline_echo: Record<string, unknown>) {
  const base = game()
  return parseGame({ ...base, role, personal: { ...base.personal, starline_echo } }).personal
    .starline_echo!
}

it('offers the station only its server-approved baffle choices', async () => {
  const echo = echoSnapshot('a', echoStation)
  const panel = mount(StarlineEchoPanel, { props: { echo, disabled: false } })
  expect(panel.findAll('button').map((x) => x.text())).toEqual(['收起', '转动'])
  expect(panel.get('button[aria-pressed="true"]').text()).toBe('收起')
  await panel.findAll('button')[1]!.trigger('click')
  expect(panel.emitted('command')).toEqual([['set_echo_baffle', 'angled']])
  expect(panel.find('.echo-profile').exists()).toBe(false)
  panel.unmount()
})

it('draws the train’s projected samples and restores verification without exposing the baffle', async () => {
  const panel = mount(StarlineEchoPanel, {
    props: { echo: echoSnapshot('b', echoTrain), disabled: false },
  })
  expect(panel.findAll('.echo-profile span')).toHaveLength(9)
  expect(panel.text()).toContain('宽散反射')
  expect(panel.text()).not.toContain('本人检修记录')
  await panel.get('button').trigger('click')
  expect(panel.emitted('command')).toEqual([['capture_echo_profile']])
  await panel.setProps({
    echo: echoSnapshot('b', {
      ...echoTrain,
      verified: true,
      commands: [],
      shape: 'unreadable',
      samples: null,
      readout: '当前回波不可读',
    }),
  })
  expect(panel.text()).toContain('轨道回声已复核')
  expect(panel.text()).toContain('当前回波不可读')
  expect(panel.find('button').exists()).toBe(false)
  panel.unmount()
})

it('rejects partner echo fields, forged commands and malformed samples', () => {
  expect(() => echoSnapshot('a', { ...echoStation, samples: echoTrain.samples })).toThrow()
  expect(() => echoSnapshot('b', { ...echoTrain, position: 'stowed' })).toThrow()
  expect(() => echoSnapshot('b', { ...echoTrain, commands: ['set_echo_baffle'] })).toThrow()
  expect(() => echoSnapshot('b', { ...echoTrain, samples: [999] })).toThrow()
})

const surveyStation = {
  role: 'a',
  phase: 'collecting',
  ready: true,
  commands: ['mark_track_reference'],
  reference_set: true,
  near_done: true,
  far_done: false,
  segment: null,
  maintenance_map: '本人维修图',
  markers: [{ key: 'private_pin', label: '本人标钉', detail: '本人现场观察' }],
  selected_marker: 'private_pin',
}
const testBatchId = 'a90a2b7f-f8fd-5400-b5fc-17dd1c8a4a12'
const testNearId = '95e35616-b67d-5f05-bbc7-5a9483a45199'
const surveyTrain = {
  role: 'b',
  phase: 'collecting',
  ready: true,
  commands: ['start_track_survey', 'take_track_sample'],
  reference_set: false,
  near_done: true,
  far_done: false,
  segment: null,
  batch_id: testBatchId,
  reference_id: null,
  verification_id: null,
  near: { id: testNearId, aim: 'near_anchor', segments: ['bridge_1', 'bridge_2'] },
  far: null,
  near_options: [],
  far_options: [],
}

function surveySnapshot(role: 'a' | 'b', starline_survey: Record<string, unknown>) {
  const base = game()
  return parseGame({ ...base, role, personal: { ...base.personal, starline_survey } }).personal
    .starline_survey!
}

it('emits explicit null for A revocation and renders only published work position', async () => {
  const panel = mount(StarlineSurveyPanel, {
    props: { survey: surveySnapshot('a', surveyStation), disabled: false },
  })
  expect(panel.text()).toContain('本人维修图')
  expect(panel.findAll('button')[0]!.attributes('aria-pressed')).toBe('true')
  expect(panel.text()).not.toContain('近端候选')
  await panel.findAll('button')[1]!.trigger('click')
  expect(panel.emitted('command')).toEqual([['mark_track_reference', null]])
  await panel.setProps({
    survey: surveySnapshot('a', {
      ...surveyStation,
      phase: 'published',
      commands: ['install_rail'],
      selected_marker: null,
      near_done: false,
      reference_set: false,
      segment: 'bridge_2',
    }),
  })
  expect(panel.text()).toContain('施工位置 · bridge_2')
  expect(panel.get('button').text()).toBe('安装已发布导轨')
  panel.unmount()
})

it('clears B candidate reads and actions when a newer snapshot invalidates the batch', async () => {
  const panel = mount(StarlineSurveyPanel, {
    props: { survey: surveySnapshot('b', surveyTrain), disabled: false },
  })
  expect(panel.text()).toContain('近端候选 · bridge_1、bridge_2')
  expect(panel.text()).not.toContain('本人维修图')
  expect(panel.get('button').text()).toBe('重开测量批次')
  await panel.setProps({
    survey: surveySnapshot('b', {
      ...surveyTrain,
      phase: 'no_batch',
      ready: false,
      near_done: false,
      commands: [],
      batch_id: null,
      near: null,
    }),
  })
  expect(panel.text()).not.toContain('近端候选')
  expect(panel.text()).toContain('等待回声复核与当前勘测条件')
  expect(panel.find('button').exists()).toBe(false)
  panel.unmount()
})

it('rejects hidden survey fields, wrong-role commands and premature public segments', () => {
  expect(() => surveySnapshot('a', { ...surveyStation, near: surveyTrain.near })).toThrow()
  expect(() => surveySnapshot('b', { ...surveyTrain, selected_marker: 'private_pin' })).toThrow()
  expect(() =>
    surveySnapshot('b', { ...surveyTrain, commands: ['mark_track_reference'] }),
  ).toThrow()
  expect(() => surveySnapshot('a', { ...surveyStation, segment: 'bridge_2' })).toThrow()
})

it('submits null only for a nullable declared parameter', async () => {
  const w = mount(ActionPanel, {
    props: {
      actions: [
        {
          id: 'choose',
          kind: 'choose',
          parameters: [
            {
              id: 'value',
              value_type: 'string',
              choices: ['marker'],
              max_length: null,
              nullable: true,
            },
          ],
        },
      ],
      disabled: false,
    },
  })
  await w.get('select').setValue('-1')
  await w.get('form').trigger('submit')
  expect(w.emitted('command')).toEqual([['choose', { value: null }]])
  w.unmount()
})
