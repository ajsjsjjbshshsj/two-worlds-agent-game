import { createPinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { createHttpClient } from '../src/services/http'
import { createSaveRecovery } from '../src/services/save-recovery'
import NetworkGate from '../src/components/NetworkGate.vue'
import { deferred } from './fixtures'
import { game } from './game-fixture'

class SaveSocket {
  static OPEN = 1
  static CONNECTING = 0
  static CLOSING = 2
  static CLOSED = 3
  static instances: SaveSocket[] = []
  readyState = SaveSocket.CONNECTING
  onmessage: ((event: MessageEvent) => void) | null = null
  onclose: ((event: CloseEvent) => void) | null = null
  send = vi.fn()
  addEventListener = vi.fn()
  close = vi.fn(() => {
    if (this.readyState === SaveSocket.CLOSED) return
    this.readyState = SaveSocket.CLOSED
  })
  static openOnConstruct = true
  constructor(readonly url: URL) {
    SaveSocket.instances.push(this)
    this.readyState = SaveSocket.openOnConstruct ? SaveSocket.OPEN : SaveSocket.CONNECTING
  }
  snapshot(save: unknown) {
    this.onmessage?.(
      new MessageEvent('message', { data: JSON.stringify({ type: 'snapshot', save }) }),
    )
  }
  end(code = 1006) {
    this.readyState = SaveSocket.CLOSED
    this.onclose?.(new CloseEvent('close', { code }))
    this.onmessage = null
    this.onclose = null
  }
}
afterEach(() => {
  SaveSocket.openOnConstruct = true
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it.each(['POST', 'DELETE'] as const)('offline %s never reaches fetch', async (method) => {
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
  const fetch = vi.fn()
  vi.stubGlobal('fetch', fetch)
  await expect(createHttpClient().request('/api/pairs', { method })).rejects.toMatchObject({
    code: 'OFFLINE',
  })
  expect(fetch).not.toHaveBeenCalled()
})

it('network UI disables native business controls without deleting page content', async () => {
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
  const w = mount(NetworkGate, {
    slots: { default: '<button>Action</button><p>Existing in-memory text</p>' },
    global: { plugins: [createPinia()] },
  })
  expect(w.get('fieldset').attributes('disabled')).toBeDefined()
  expect(w.get('[role=status]').text()).toContain('离线')
  expect(w.text()).toContain('Existing in-memory text')
  w.unmount()
})

it('game local audio and reading controls remain usable offline', () => {
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
  const w = mount(NetworkGate, {
    props: { localControls: true },
    slots: { default: '<button>Mute local audio</button>' },
  })
  expect(w.get('fieldset').attributes('disabled')).toBeUndefined()
  expect(w.get('[role=status]').text()).toContain('离线')
  w.unmount()
})

it('actual offline/online cycle verifies the account before reading or connecting', async () => {
  const clock = vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
  const verification = deferred<boolean>()
  const read = vi.fn().mockResolvedValue(true)
  const verify = vi.fn(() => verification.promise)
  const status = vi.fn()
  const recovery = createSaveRecovery('save_one', {
    current: () => true,
    hasSnapshot: () => false,
    read,
    verify,
    status,
    accept: () => false,
    denied: vi.fn(),
  })
  await recovery.open()
  clock.mockReturnValue(false)
  window.dispatchEvent(new Event('offline'))
  read.mockClear()
  clock.mockReturnValue(true)
  window.dispatchEvent(new Event('online'))
  expect(verify).toHaveBeenCalledOnce()
  expect(read).not.toHaveBeenCalled()
  verification.resolve(true)
  await flushPromises()
  expect(read).toHaveBeenCalledOnce()
  recovery.stop()
})

it('a visible document reconnects after pagehide when the browser skips pageshow', async () => {
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
  const verify = vi.fn().mockResolvedValue(true)
  const read = vi.fn().mockResolvedValue(true)
  const recovery = createSaveRecovery('save_one', {
    current: () => true,
    hasSnapshot: () => true,
    read,
    verify,
    status: vi.fn(),
    accept: () => false,
    denied: vi.fn(),
  })
  await recovery.open()
  window.dispatchEvent(new Event('pagehide'))
  verify.mockClear()
  read.mockClear()
  window.dispatchEvent(new Event('online'))
  await flushPromises()
  expect(verify).toHaveBeenCalledOnce()
  expect(read).toHaveBeenCalledOnce()
  recovery.stop()
})

it('reconnects after an offline event that arrives once the browser is already online', async () => {
  vi.useFakeTimers()
  const online = vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
  const verify = vi.fn().mockResolvedValue(true)
  const read = vi.fn().mockResolvedValue(true)
  const recovery = createSaveRecovery('save_one', {
    current: () => true,
    hasSnapshot: () => true,
    read,
    verify,
    status: vi.fn(),
    accept: () => false,
    denied: vi.fn(),
  })
  await recovery.open()
  verify.mockClear()
  read.mockClear()
  online.mockReturnValue(false)
  window.dispatchEvent(new Event('offline'))
  online.mockReturnValue(true)
  window.dispatchEvent(new Event('online'))
  window.dispatchEvent(new Event('offline'))
  await vi.advanceTimersByTimeAsync(0)
  expect(verify).toHaveBeenCalled()
  expect(read).toHaveBeenCalled()
  recovery.stop()
  vi.useRealTimers()
})

it('reconnects after pagehide when the document never actually hides', async () => {
  vi.useFakeTimers()
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
  const verify = vi.fn().mockResolvedValue(true)
  const read = vi.fn().mockResolvedValue(true)
  const recovery = createSaveRecovery('save_one', {
    current: () => true,
    hasSnapshot: () => true,
    read,
    verify,
    status: vi.fn(),
    accept: () => false,
    denied: vi.fn(),
  })
  await recovery.open()
  verify.mockClear()
  read.mockClear()
  window.dispatchEvent(new Event('pagehide'))
  await vi.advanceTimersByTimeAsync(0)
  expect(verify).toHaveBeenCalled()
  expect(read).toHaveBeenCalled()
  recovery.stop()
  vi.useRealTimers()
})

it('opens one socket after a hung session check and applies only the server snapshot', async () => {
  vi.useFakeTimers()
  vi.spyOn(Math, 'random').mockReturnValue(0)
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
  SaveSocket.instances = []
  vi.stubGlobal('WebSocket', SaveSocket)
  const verify = vi.fn(() => new Promise<boolean>(() => {}))
  const read = vi.fn().mockResolvedValue(true)
  const accepted: unknown[] = []
  const recovery = createSaveRecovery('save_one', {
    current: () => true,
    hasSnapshot: () => true,
    read,
    verify,
    status: vi.fn(),
    accept: (snapshot) => {
      accepted.push(snapshot.id)
      return true
    },
    denied: vi.fn(),
  })
  await recovery.open()
  expect(SaveSocket.instances).toHaveLength(1)
  SaveSocket.instances[0]!.snapshot(game())
  expect(accepted).toEqual(['save_one'])
  read.mockClear()
  accepted.length = 0
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
  window.dispatchEvent(new Event('offline'))
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
  window.dispatchEvent(new Event('online'))
  await vi.advanceTimersByTimeAsync(3999)
  expect(SaveSocket.instances).toHaveLength(1)
  expect(read).not.toHaveBeenCalled()
  await vi.advanceTimersByTimeAsync(1)
  expect(SaveSocket.instances).toHaveLength(2)
  expect(read).toHaveBeenCalledOnce()
  expect(accepted).toEqual([])
  SaveSocket.instances[1]!.snapshot(game())
  expect(accepted).toEqual(['save_one'])
  recovery.stop()
  SaveSocket.instances[1]!.end(1006)
  await vi.advanceTimersByTimeAsync(30000)
  expect(SaveSocket.instances).toHaveLength(2)
  vi.useRealTimers()
})

it.each([4401, 4403, 4404])(
  'a handshake rejection %s delivers no snapshot and does not reconnect',
  async (code) => {
    vi.useFakeTimers()
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
    SaveSocket.instances = []
    vi.stubGlobal('WebSocket', SaveSocket)
    const accepted: unknown[] = []
    const denied: number[] = []
    const recovery = createSaveRecovery('save_one', {
      current: () => true,
      hasSnapshot: () => true,
      read: vi.fn().mockResolvedValue(true),
      verify: () => new Promise<boolean>(() => {}),
      status: vi.fn(),
      accept: (snapshot) => {
        accepted.push(snapshot)
        return true
      },
      denied: (closed) => denied.push(closed),
    })
    const opening = recovery.open()
    await vi.advanceTimersByTimeAsync(4000)
    await opening
    SaveSocket.instances[0]!.end(code)
    await vi.advanceTimersByTimeAsync(30000)
    expect(accepted).toEqual([])
    expect(denied).toEqual([code])
    expect(SaveSocket.instances).toHaveLength(1)
    recovery.stop()
    vi.useRealTimers()
  },
)

it('an explicit verification failure never opens a socket', async () => {
  vi.useFakeTimers()
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
  SaveSocket.instances = []
  vi.stubGlobal('WebSocket', SaveSocket)
  const recovery = createSaveRecovery('save_one', {
    current: () => true,
    hasSnapshot: () => true,
    read: vi.fn().mockResolvedValue(true),
    verify: vi.fn().mockResolvedValue(false),
    status: vi.fn(),
    accept: () => true,
    denied: vi.fn(),
  })
  await recovery.open()
  expect(SaveSocket.instances).toHaveLength(1)
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
  window.dispatchEvent(new Event('offline'))
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
  window.dispatchEvent(new Event('online'))
  await vi.advanceTimersByTimeAsync(30000)
  expect(SaveSocket.instances).toHaveLength(1)
  recovery.stop()
  vi.useRealTimers()
})

it('a closed socket can be replaced and its late snapshot is ignored', async () => {
  vi.useFakeTimers()
  vi.spyOn(Math, 'random').mockReturnValue(0)
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
  SaveSocket.instances = []
  vi.stubGlobal('WebSocket', SaveSocket)
  const accepted: string[] = []
  const recovery = createSaveRecovery('save_one', {
    current: () => true,
    hasSnapshot: () => true,
    read: vi.fn().mockResolvedValue(true),
    verify: vi.fn().mockResolvedValue(true),
    status: vi.fn(),
    accept: (snapshot) => {
      accepted.push(snapshot.id)
      return true
    },
    denied: vi.fn(),
  })
  await recovery.open()
  const first = SaveSocket.instances[0]!
  first.snapshot(game())
  first.end(1006)
  await vi.advanceTimersByTimeAsync(400)
  expect(SaveSocket.instances).toHaveLength(2)
  first.snapshot({ ...game(), id: 'save_late' })
  SaveSocket.instances[1]!.snapshot(game())
  expect(accepted).toEqual(['save_one', 'save_one'])
  recovery.stop()
  vi.useRealTimers()
})

it('an unopened handshake plus HTTP 401 stops without another socket', async () => {
  vi.useFakeTimers()
  vi.spyOn(Math, 'random').mockReturnValue(0)
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
  SaveSocket.openOnConstruct = false
  SaveSocket.instances = []
  vi.stubGlobal('WebSocket', SaveSocket)
  const denied: number[] = []
  const recovery = createSaveRecovery('save_one', {
    current: () => true,
    hasSnapshot: () => true,
    read: vi.fn().mockResolvedValue(true),
    verify: vi.fn().mockResolvedValue(false),
    status: vi.fn(),
    accept: () => true,
    denied: (code) => denied.push(code),
  })
  await recovery.open()
  expect(SaveSocket.instances).toHaveLength(1)
  SaveSocket.instances[0]!.end(1006)
  await vi.advanceTimersByTimeAsync(1000)
  expect(denied).toEqual([4401])
  expect(SaveSocket.instances).toHaveLength(1)
  await vi.advanceTimersByTimeAsync(30000)
  expect(SaveSocket.instances).toHaveLength(1)
  recovery.stop()
})

it('an unopened handshake during a transport failure does not expire the session', async () => {
  vi.useFakeTimers()
  vi.spyOn(Math, 'random').mockReturnValue(0)
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
  SaveSocket.openOnConstruct = false
  SaveSocket.instances = []
  vi.stubGlobal('WebSocket', SaveSocket)
  const denied: number[] = []
  const recovery = createSaveRecovery('save_one', {
    current: () => true,
    hasSnapshot: () => true,
    read: vi.fn().mockResolvedValue(true),
    verify: vi.fn().mockResolvedValue('unavailable'),
    status: vi.fn(),
    accept: () => true,
    denied: (code) => denied.push(code),
  })
  await recovery.open()
  SaveSocket.instances[0]!.end(1006)
  await vi.advanceTimersByTimeAsync(30000)
  expect(denied).toEqual([])
  expect(SaveSocket.instances).toHaveLength(1)
  recovery.stop()
})

it('a hung session check opens at most two sockets that never complete the handshake', async () => {
  vi.useFakeTimers()
  vi.spyOn(Math, 'random').mockReturnValue(0)
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
  SaveSocket.openOnConstruct = false
  SaveSocket.instances = []
  vi.stubGlobal('WebSocket', SaveSocket)
  const recovery = createSaveRecovery('save_one', {
    current: () => true,
    hasSnapshot: () => true,
    read: vi.fn().mockResolvedValue(true),
    verify: () => new Promise<boolean>(() => {}),
    status: vi.fn(),
    accept: () => true,
    denied: vi.fn(),
  })
  await recovery.open()
  SaveSocket.instances[0]!.end(1006)
  await vi.advanceTimersByTimeAsync(5000)
  expect(SaveSocket.instances).toHaveLength(2)
  SaveSocket.instances[1]!.end(1006)
  await vi.advanceTimersByTimeAsync(30000)
  expect(SaveSocket.instances).toHaveLength(2)
  recovery.stop()
})

it('recovers from two unopened handshakes once HTTP verifies the session again', async () => {
  vi.useFakeTimers()
  vi.spyOn(Math, 'random').mockReturnValue(0)
  const network = vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
  SaveSocket.instances = []
  vi.stubGlobal('WebSocket', SaveSocket)
  const verification = deferred<boolean>()
  const verify = vi.fn(() => verification.promise)
  const read = vi.fn().mockResolvedValue(true)
  const denied = vi.fn()
  const accept = vi.fn().mockReturnValue(true)
  const status = vi.fn()
  const recovery = createSaveRecovery('save_one', {
    current: () => true,
    hasSnapshot: () => true,
    read,
    verify,
    status,
    accept,
    denied,
  })
  await recovery.open()
  const first = SaveSocket.instances[0]!
  first.snapshot(game())
  SaveSocket.openOnConstruct = false
  network.mockReturnValue(false)
  window.dispatchEvent(new Event('offline'))
  network.mockReturnValue(true)
  window.dispatchEvent(new Event('online'))
  await vi.advanceTimersByTimeAsync(4000)
  expect(SaveSocket.instances).toHaveLength(2)
  SaveSocket.instances[1]!.end(1006)
  await vi.advanceTimersByTimeAsync(4500)
  expect(SaveSocket.instances).toHaveLength(3)
  SaveSocket.instances[2]!.end(1006)
  await vi.advanceTimersByTimeAsync(30000)
  expect(SaveSocket.instances).toHaveLength(3)
  expect(verify.mock.calls.length).toBeGreaterThan(2)
  expect(denied).not.toHaveBeenCalled()
  SaveSocket.openOnConstruct = true
  verification.resolve(true)
  await vi.advanceTimersByTimeAsync(16000)
  expect(SaveSocket.instances).toHaveLength(4)
  first.snapshot({ ...game(), version: 99 })
  SaveSocket.instances[3]!.snapshot({ ...game(), version: 2 })
  expect(accept).toHaveBeenCalledTimes(2)
  expect(accept).toHaveBeenLastCalledWith(expect.objectContaining({ version: 2 }), true)
  expect(status).toHaveBeenLastCalledWith('live', true)
  recovery.stop()
  const reads = read.mock.calls.length
  await vi.advanceTimersByTimeAsync(60000)
  expect(SaveSocket.instances).toHaveLength(4)
  expect(read).toHaveBeenCalledTimes(reads)
})

it('a hidden document does not open a socket when the network returns', async () => {
  vi.useFakeTimers()
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => true })
  SaveSocket.instances = []
  vi.stubGlobal('WebSocket', SaveSocket)
  const recovery = createSaveRecovery('save_one', {
    current: () => true,
    hasSnapshot: () => true,
    read: vi.fn().mockResolvedValue(true),
    verify: vi.fn().mockResolvedValue(true),
    status: vi.fn(),
    accept: () => true,
    denied: vi.fn(),
  })
  await recovery.open()
  window.dispatchEvent(new Event('online'))
  await vi.advanceTimersByTimeAsync(30000)
  expect(SaveSocket.instances).toHaveLength(0)
  recovery.stop()
  Reflect.deleteProperty(document, 'hidden')
  vi.useRealTimers()
})

it('a hidden document stays suspended when the network returns', async () => {
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => true })
  const verify = vi.fn().mockResolvedValue(true)
  const recovery = createSaveRecovery('save_one', {
    current: () => true,
    hasSnapshot: () => true,
    read: vi.fn().mockResolvedValue(true),
    verify,
    status: vi.fn(),
    accept: () => false,
    denied: vi.fn(),
  })
  await recovery.open()
  verify.mockClear()
  window.dispatchEvent(new Event('online'))
  await flushPromises()
  expect(verify).not.toHaveBeenCalled()
  recovery.stop()
  Reflect.deleteProperty(document, 'hidden')
})
