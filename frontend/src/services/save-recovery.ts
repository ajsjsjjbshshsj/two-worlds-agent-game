import type { GameSnapshot } from '../types/game'
import { connectSaveSocket } from './websocket'

const RETRY_MS = [500, 1000, 2000, 4000, 8000, 15000]
const HTTP_INTERVAL = 15000
const SOCKET_DEADLINE = 25000
const VERIFY_DEADLINE = 4000
const MAX_UNOPENED_HANDSHAKES = 2

export function retryDelay(attempt: number) {
  return Math.round(RETRY_MS[Math.min(attempt, RETRY_MS.length - 1)]! * (0.8 + Math.random() * 0.4))
}

export type SyncStatus = 'idle' | 'connecting' | 'live' | 'http' | 'offline' | 'paused' | 'blocked'

interface RecoveryOptions {
  current: () => boolean
  verify: () => Promise<boolean | 'unavailable'>
  read: (signal: AbortSignal) => Promise<boolean>
  hasSnapshot: () => boolean
  accept: (snapshot: GameSnapshot, initial: boolean) => boolean
  status: (status: SyncStatus, confirmed: boolean) => void
  denied: (code: number) => void
}

export function createSaveRecovery(id: string, options: RecoveryOptions) {
  let stopped = false
  let paused = true
  let pageHidden = false
  let needsVerification = false
  // HTTP verification timed out. One socket may open so the server can
  // authenticate the cookie before it sends a snapshot. Timeout is not approval.
  let handshakeAuth = false
  let unopenedHandshakes = 0
  let live = false
  let state: SyncStatus = 'connecting'
  let confirmationGeneration = 0
  let activityGeneration = 0
  let failures = 0
  let closeSocket: (() => void) | undefined
  let request: { controller: AbortController; done: Promise<void> } | undefined
  let retryTimer: number | undefined
  let pollTimer: number | undefined
  let watchdog: number | undefined
  let reviveTimer: number | undefined
  let cycling = false

  const available = () => !document.hidden && !pageHidden && navigator.onLine
  const active = () => !stopped && !paused && available() && options.current()

  function publish(next: SyncStatus, confirmed: boolean) {
    state = next
    options.status(next, confirmed)
  }

  function disconnect() {
    window.clearTimeout(watchdog)
    closeSocket?.()
    closeSocket = undefined
    live = false
  }

  function cancelWork() {
    activityGeneration++
    window.clearTimeout(retryTimer)
    retryTimer = undefined
    window.clearTimeout(pollTimer)
    disconnect()
    request?.controller.abort()
    request = undefined
  }

  function scheduleRetry() {
    if (retryTimer !== undefined || !active()) return
    retryTimer = window.setTimeout(() => {
      retryTimer = undefined
      void cycle()
    }, retryDelay(failures++))
  }

  function scheduleRevive() {
    // Offline and pagehide can arrive after the document is already visible
    // and online. One later look at that state restarts recovery; waiting for
    // another event leaves every socket closed.
    if (stopped || reviveTimer !== undefined) return
    reviveTimer = window.setTimeout(() => {
      reviveTimer = undefined
      if (stopped || cycling) return
      if (!document.hidden) pageHidden = false
      if (!available() || !options.current()) return
      if (!paused && (live || closeSocket || retryTimer !== undefined)) return
      paused = false
      publish('connecting', false)
      void cycle()
    }, 0)
  }

  function deny(code: number) {
    stop()
    publish('blocked', false)
    options.denied(code)
  }

  function lostSocket(code: number, opened = true) {
    const invalidate = live || state === 'connecting'
    disconnect()
    if (code === 4401 || code === 4403 || code === 4404) {
      deny(code)
      return
    }
    if (!opened) {
      // The HTTP upgrade was refused or died before the socket opened.
      // Recheck the account. Do not treat this as an ordinary network drop.
      unopenedHandshakes += 1
      needsVerification = true
      handshakeAuth = false
      if (invalidate || state !== 'http') publish('offline', false)
      scheduleRetry()
      return
    }
    unopenedHandshakes = 0
    if (invalidate) confirmationGeneration++
    if (invalidate || state !== 'http') publish('offline', false)
    scheduleRetry()
  }

  function expectActivity() {
    window.clearTimeout(watchdog)
    watchdog = window.setTimeout(() => {
      if (active()) lostSocket(1006, live)
    }, SOCKET_DEADLINE)
  }

  function connect() {
    // A timed-out HTTP check may open one socket. The server still authenticates
    // that handshake and must not send a snapshot until it does. An explicit
    // rejection never reaches this branch.
    const handshake = handshakeAuth && unopenedHandshakes < MAX_UNOPENED_HANDSHAKES
    if (
      !active() ||
      (needsVerification && !handshake) ||
      unopenedHandshakes >= MAX_UNOPENED_HANDSHAKES ||
      closeSocket ||
      retryTimer !== undefined ||
      !options.hasSnapshot()
    )
      return
    if (handshake) handshakeAuth = false
    let close: () => void
    const owned = () => closeSocket === close
    try {
      close = connectSaveSocket(
        id,
        () => active() && owned(),
        (next) => {
          if (!owned() || !active() || !options.accept(next, !live)) return
          // The snapshot arrived only after the server accepted the cookie.
          needsVerification = false
          handshakeAuth = false
          unopenedHandshakes = 0
          live = true
          failures = 0
          publish('live', true)
          expectActivity()
        },
        (code, opened) => {
          if (!owned() || stopped) return
          if (!active()) {
            closeSocket = undefined
            live = false
            if (code === 4401 || code === 4403 || code === 4404 || !opened) lostSocket(code, opened)
            else scheduleRevive()
            return
          }
          lostSocket(code, opened)
        },
        () => {
          if (live && owned()) expectActivity()
        },
      )
      closeSocket = close
      expectActivity()
    } catch {
      lostSocket(1006, false)
    }
  }

  function refresh() {
    if (request) return request.done
    window.clearTimeout(pollTimer)
    const controller = new AbortController()
    const generation = confirmationGeneration
    const done = options
      .read(controller.signal)
      .then((confirmed) => {
        if (!active() || controller.signal.aborted || live || generation !== confirmationGeneration)
          return
        if (confirmed && state === 'offline') publish('http', true)
        else if (!confirmed && state === 'http') publish('offline', false)
        else publish(state, confirmed)
      })
      .finally(() => {
        if (request?.controller !== controller) return
        request = undefined
        if (active()) pollTimer = window.setTimeout(() => void refresh(), HTTP_INTERVAL)
      })
    request = { controller, done }
    return done
  }

  async function cycle() {
    if (!active() || cycling) return
    cycling = true
    const generation = activityGeneration
    try {
      if (needsVerification) {
        // Timeout is not approval. A false result is a rejected account.
        // "unavailable" is a transport problem and must not expire the session.
        let timer: number | undefined
        const outcome = await Promise.race([
          options.verify().then(
            (ok) => {
              window.clearTimeout(timer)
              if (ok === 'unavailable') return 'unavailable' as const
              return ok ? ('ok' as const) : ('no' as const)
            },
            () => {
              window.clearTimeout(timer)
              return 'unavailable' as const
            },
          ),
          new Promise<'timeout'>((resolve) => {
            timer = window.setTimeout(() => resolve('timeout'), VERIFY_DEADLINE)
          }),
        ])
        if (!active() || generation !== activityGeneration) return
        if (outcome === 'no') {
          // HTTP proved the account is gone. Stop private access and sockets.
          deny(4401)
          return
        }
        if (outcome === 'unavailable') {
          handshakeAuth = false
          scheduleRetry()
          return
        }
        if (outcome === 'ok') {
          needsVerification = false
          handshakeAuth = false
          // A fresh HTTP confirmation renews the handshake allowance.
          // Keep transport backoff until an authenticated socket delivers a snapshot.
          unopenedHandshakes = 0
        } else if (unopenedHandshakes < MAX_UNOPENED_HANDSHAKES) handshakeAuth = true
        else {
          handshakeAuth = false
          scheduleRetry()
          return
        }
      }
      const reading = refresh()
      connect()
      await reading
      if (generation !== activityGeneration) return
      connect()
      if (!closeSocket) scheduleRetry()
    } finally {
      cycling = false
      if (!stopped && !active()) scheduleRevive()
    }
  }

  function suspend() {
    paused = true
    needsVerification = true // Online is a hint; every gap must recheck the session.
    handshakeAuth = false
    cancelWork()
    publish(document.hidden || pageHidden ? 'paused' : 'offline', false)
    window.clearTimeout(reviveTimer)
    reviveTimer = undefined
    scheduleRevive()
  }

  function resume() {
    // A visible document is not frozen. Headless focus changes can emit
    // pagehide without a later pageshow, which would otherwise block reconnect.
    if (!document.hidden) pageHidden = false
    if (!available()) suspend()
    else if (paused && !stopped && options.current()) {
      window.clearTimeout(reviveTimer)
      reviveTimer = undefined
      paused = false
      publish('connecting', false)
      void cycle()
    }
  }

  function onPageHide() {
    pageHidden = true
    suspend()
  }
  function onPageShow() {
    pageHidden = false
    resume()
  }
  document.addEventListener('visibilitychange', resume)
  window.addEventListener('offline', suspend)
  window.addEventListener('online', resume)
  window.addEventListener('pagehide', onPageHide)
  window.addEventListener('pageshow', onPageShow)

  function stop() {
    stopped = true
    handshakeAuth = false
    unopenedHandshakes = 0
    window.clearTimeout(reviveTimer)
    reviveTimer = undefined
    cancelWork()
    document.removeEventListener('visibilitychange', resume)
    window.removeEventListener('offline', suspend)
    window.removeEventListener('online', resume)
    window.removeEventListener('pagehide', onPageHide)
    window.removeEventListener('pageshow', onPageShow)
  }

  async function open() {
    if (stopped) return
    if (!available()) {
      suspend()
      return
    }
    paused = false
    window.clearTimeout(retryTimer)
    retryTimer = undefined
    await cycle()
  }

  return { open, stop }
}
