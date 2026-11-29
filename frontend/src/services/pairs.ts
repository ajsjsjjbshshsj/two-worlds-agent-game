import { createHttpClient } from './http'
import { identifier, list, parseInvitation, parseJoined, parsePair } from '../types/resources'
const http = createHttpClient()
export const pairApi = {
  async list() {
    return list(await http.request('/api/pairs', { privateSession: true }), parsePair)
  },
  async confirmJoin(pairInvite: string) {
    const result = await http.request('/api/pairs', { privateSession: true, pairInvite })
    return result === null ? null : parseJoined(result)
  },
  async create() {
    return parseInvitation(
      await http.request('/api/pairs', { method: 'POST', privateSession: true }),
    )
  },
  async refresh(id: string) {
    return parseInvitation(
      await http.request(`/api/pairs/${identifier(id)}/invite`, {
        method: 'POST',
        privateSession: true,
      }),
    )
  },
  async join(invite_token: string) {
    return parseJoined(
      await http.request('/api/pairs/join', {
        method: 'POST',
        privateSession: true,
        body: { invite_token },
      }),
    )
  },
}
