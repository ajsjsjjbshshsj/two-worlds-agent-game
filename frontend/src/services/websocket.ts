import { apiBaseUrl } from './http'
import { object, parseGame, type GameSnapshot } from '../types/game'
import { identifier } from '../types/resources'

export function connectSaveSocket(
  id: string,
  current: () => boolean,
  onSnapshot: (snapshot: GameSnapshot) => void,
  onClose: (code: number, opened: boolean) => void,
  onPong: () => void,
) {
  const url = new URL(`${apiBaseUrl()}/api/ws/saves/${identifier(id)}`, window.location.href)
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
  const socket = new WebSocket(url)
  // A handshake rejected before accept never fires open. Chromium then reports
  // 1006, which is not the same as a live socket dropping later.
  let opened = socket.readyState === WebSocket.OPEN
  socket.addEventListener('open', () => {
    opened = true
  })
  socket.onmessage = ({ data }) => {
    if (!current() || typeof data !== 'string') return
    try {
      const message = object(JSON.parse(data))
      if (Object.keys(message).length !== 2) return
      if (message.type === 'snapshot') onSnapshot(parseGame(message.save))
      if (
        message.type === 'ping' &&
        typeof message.id === 'number' &&
        Number.isSafeInteger(message.id) &&
        message.id > 0 &&
        socket.readyState === WebSocket.OPEN
      ) {
        socket.send(JSON.stringify({ type: 'pong', id: message.id }))
        onPong()
      }
    } catch {
      // Malformed messages and a socket closing during a pong cannot update game state.
    }
  }
  socket.onclose = ({ code }) => {
    socket.onmessage = null
    socket.onclose = null
    // The owner decides whether this socket is still current. Skipping the
    // callback here kept a closed socket registered and blocked the next one.
    onClose(code, opened)
  }
  return () => {
    socket.onmessage = null
    socket.onclose = null
    if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)
      socket.close()
  }
}
