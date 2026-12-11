import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import GameCutscenes from '../src/3d/cutscenes/GameCutscenes.vue'
import { playMedia } from '../src/3d/cutscenes/media-player'
import { parseGame } from '../src/types/game'
import { game } from './game-fixture'

const aCue = 'boarding_a_rail_connection'
const bCue = 'boarding_b_station_ambience'
const motion = new EventTarget() as EventTarget & { matches: boolean }
const handles = ['blob:role-a', 'blob:poster']
let hidden = false
let online = true
let urlIndex = 0

function frame(version: number, role: 'a' | 'b' = 'a', save = 'save_one', restored = false) {
  const source = game()
  return {
    ...parseGame({
      ...source,
      id: save,
      role,
      version,
      script_id: 'starline',
      script_version: '1.2.0',
      scene_id: 'boarding',
      public: {
        ...source.public,
        recap: {
          milestones: version
            ? [
                {
                  kind: 'rail_installed',
                  subject_id: 'rail_installed',
                  version,
                  ordinal: 1,
                  text: '接通',
                },
              ]
            : [],
        },
      },
      presentation: {
        background: { kind: 'image', asset_id: 'poster', alt_text: '场景', transcript: null },
        cues: [
          {
            id: role === 'a' ? aCue : bCue,
            alt_text: '接通',
            assets:
              role === 'a'
                ? [{ asset_id: 'a_sound', kind: 'sfx', alt_text: '扣合', transcript: null }]
                : [],
          },
        ],
      },
    }),
    from_realtime: true as const,
    ...(restored ? { restored: true as const } : {}),
  }
}

function player() {
  return mount(GameCutscenes, {
    props: { snapshot: frame(22), ready: true, sessionGeneration: 1 },
    global: { plugins: [createPinia()] },
  })
}

function returnMedia(input: RequestInfo | URL) {
  const type = String(input).endsWith('/poster') ? 'image/png' : 'audio/wav'
  return Promise.resolve(new Response('fixture', { headers: { 'Content-Type': type } }))
}

beforeEach(() => {
  hidden = false
  online = true
  urlIndex = 0
  motion.matches = false
  vi.spyOn(document, 'hidden', 'get').mockImplementation(() => hidden)
  vi.spyOn(navigator, 'onLine', 'get').mockImplementation(() => online)
  vi.stubGlobal('matchMedia', () => motion)
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue()
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {})
  vi.spyOn(HTMLMediaElement.prototype, 'load').mockImplementation(() => {})
  vi.stubGlobal(
    'URL',
    class extends URL {
      static createObjectURL = vi.fn(() => handles[urlIndex++] ?? 'blob:asset')
      static revokeObjectURL = vi.fn()
    },
  )
  vi.stubGlobal('fetch', vi.fn(returnMedia))
})

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

it('releases a real media element on end and ignores events and a late play rejection', async () => {
  const element = document.createElement('video')
  let reject!: (reason: Error) => void
  vi.mocked(element.play).mockReturnValueOnce(new Promise((_, fail) => (reject = fail)))
  const ended = vi.fn()
  const failed = vi.fn()
  playMedia(element, '/clip.webm', new AbortController().signal, ended, failed)
  expect(element.getAttribute('src')).toBe('/clip.webm')
  element.dispatchEvent(new Event('ended'))
  reject(new Error('late'))
  element.dispatchEvent(new Event('error'))
  await flushPromises()
  expect(ended).toHaveBeenCalledOnce()
  expect(failed).not.toHaveBeenCalled()
  expect(element.getAttribute('src')).toBeNull()
  expect(element.load).toHaveBeenCalledOnce()
})

it('starts the next accepted cue after native end and follows the video clock', async () => {
  const w = player()
  expect(w.find('video').exists()).toBe(false)
  await w.setProps({ snapshot: frame(23) })
  const first = w.get('video')
  expect(first.attributes('src')).toContain('webm')
  expect(w.get('[data-cutscene-caption]').text()).toContain('导轨完成接合')
  first.element.currentTime = 1.75
  await first.trigger('timeupdate')
  expect(w.get('[data-cutscene-caption]').text()).toContain('双方可以继续')
  await w.setProps({ snapshot: frame(24) })
  expect(w.get('video').element).toBe(first.element)
  await first.trigger('ended')
  const next = w.get('video')
  expect(next.element).not.toBe(first.element)
  expect(first.attributes('src')).toBeUndefined()
  await first.trigger('error')
  expect(w.get('video').element).toBe(next.element)
  await w.get('button:last-child').trigger('click')
  expect(w.find('video').exists()).toBe(false)
  w.unmount()
})

it('plays a scoped audio resource on user request and revokes it after natural end', async () => {
  const w = player()
  await w.setProps({ snapshot: frame(23) })
  await flushPromises()
  expect(fetch).toHaveBeenCalledWith(
    '/api/saves/save_one/media/a_sound',
    expect.objectContaining({ credentials: 'include', cache: 'no-store' }),
  )
  expect(w.get('audio').attributes('src')).toBeUndefined()
  await w.get('button:not(:last-child)').trigger('click')
  expect(w.get('audio').attributes('src')).toBe('blob:role-a')
  await w.get('audio').trigger('ended')
  expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:role-a')
  expect(w.get('audio').attributes('src')).toBeUndefined()
  expect(w.find('video').exists()).toBe(true)
  w.unmount()
})

it('releases sound on media error while the video continues', async () => {
  const w = player()
  await w.setProps({ snapshot: frame(23) })
  await flushPromises()
  await w.get('button:not(:last-child)').trigger('click')
  await w.get('audio').trigger('error')
  expect(w.get('audio').attributes('src')).toBeUndefined()
  expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:role-a')
  expect(w.find('video').exists()).toBe(true)
  expect(w.text()).toContain('演出声音暂不可用')
  w.unmount()
})

it('recovers from video decode failure with a still, and audio fetch failure leaves video usable', async () => {
  vi.mocked(fetch).mockRejectedValueOnce(new Error('audio unavailable'))
  const w = player()
  await w.setProps({ snapshot: frame(23) })
  await flushPromises()
  expect(w.text()).toContain('演出声音暂不可用')
  await w.get('video').trigger('error')
  expect(w.find('video').exists()).toBe(false)
  expect(w.get('img').attributes('src')).toBeTruthy()
  expect(w.text()).toContain('已显示静态画面')
  await flushPromises()
  await w.get('button').trigger('click')
  expect(w.find('[data-cutscene]').exists()).toBe(false)
  expect(URL.revokeObjectURL).toHaveBeenCalled()
  w.unmount()
})

it('never mounts a video in reduced motion and releases playback if the preference changes', async () => {
  motion.matches = true
  const w = player()
  await w.setProps({ snapshot: frame(23) })
  expect(w.find('video').exists()).toBe(false)
  expect(w.get('img').attributes('src')).toBeTruthy()
  expect(w.get('[data-cutscene-caption]').text()).toBe('导轨已接通。')
  await w.get('button').trigger('click')
  motion.matches = false
  motion.dispatchEvent(new Event('change'))
  let rejectOldPlay!: (reason: DOMException) => void
  vi.mocked(HTMLMediaElement.prototype.play).mockReturnValueOnce(
    new Promise((_, reject) => (rejectOldPlay = reject)),
  )
  await w.setProps({ snapshot: frame(24) })
  const previous = w.get('video')
  motion.matches = true
  motion.dispatchEvent(new Event('change'))
  await flushPromises()
  rejectOldPlay(new DOMException('Playback was interrupted', 'AbortError'))
  await flushPromises()
  expect(previous.attributes('src')).toBeUndefined()
  expect(w.find('img').exists()).toBe(true)
  expect(w.text()).not.toContain('视频暂不可用')
  w.unmount()
})

it.each(['background', 'offline'] as const)(
  'cancels during %s and only plays a newer accepted version after recovery',
  async (reason) => {
    const w = player()
    await w.setProps({ snapshot: frame(23) })
    const video = w.get('video')
    if (reason === 'background') {
      hidden = true
      document.dispatchEvent(new Event('visibilitychange'))
    } else {
      online = false
      window.dispatchEvent(new Event('offline'))
    }
    await w.setProps({ ready: false })
    expect(video.attributes('src')).toBeUndefined()
    expect(w.find('[data-cutscene]').exists()).toBe(false)
    await w.setProps({ snapshot: frame(24, 'a', 'save_one', true) })
    hidden = false
    online = true
    document.dispatchEvent(new Event('visibilitychange'))
    window.dispatchEvent(new Event('online'))
    await w.setProps({ ready: true })
    expect(w.find('video').exists()).toBe(false)
    await w.setProps({ snapshot: frame(25) })
    expect(w.find('video').exists()).toBe(true)
    w.unmount()
  },
)

it('isolates save and role changes, revokes late media, and releases on route unmount', async () => {
  const w = player()
  let deliver!: (response: Response) => void
  vi.mocked(fetch).mockReturnValueOnce(new Promise((resolve) => (deliver = resolve)))
  await w.setProps({ snapshot: frame(23) })
  const a = w.get('video')
  await w.setProps({ snapshot: frame(0, 'a', 'save_two') })
  expect(a.attributes('src')).toBeUndefined()
  expect(w.find('video').exists()).toBe(false)
  await w.setProps({ snapshot: frame(0, 'b', 'save_two') })
  deliver(new Response('late', { headers: { 'Content-Type': 'audio/wav' } }))
  await w.setProps({ snapshot: frame(1, 'b', 'save_two') })
  await flushPromises()
  expect(w.get('[data-cutscene]').attributes('data-cutscene')).toBe(bCue)
  expect(fetch).toHaveBeenCalledTimes(1)
  expect(w.text()).not.toContain('播放演出声音')
  const b = w.get('video')
  await a.trigger('ended')
  expect(w.get('video').element).toBe(b.element)
  w.unmount()
  expect(b.attributes('src')).toBeUndefined()
})

it('uses stills for data saving and clears a protected poster before a page-cache restore', async () => {
  const connection = Object.assign(new EventTarget(), { saveData: true })
  vi.stubGlobal('navigator', Object.create(navigator, { connection: { value: connection } }))
  const w = player()
  await w.setProps({ snapshot: frame(23) })
  await flushPromises()
  expect(w.find('video').exists()).toBe(false)
  expect(w.get('img').attributes('src')).toBe('blob:role-a')
  window.dispatchEvent(new Event('pagehide'))
  await flushPromises()
  expect(w.find('img').exists()).toBe(false)
  expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:role-a')
  window.dispatchEvent(new Event('pageshow'))
  await flushPromises()
  expect(w.find('[data-cutscene]').exists()).toBe(false)
  w.unmount()
})
