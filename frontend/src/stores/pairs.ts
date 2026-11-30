import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'
import { useIdentityStore } from './identity'
import { pairApi } from '../services/pairs'
import { ApiError } from '../services/http'
import type { PairSummary, Invitation } from '../types/resources'

export const usePairsStore = defineStore('pairs', () => {
  const identity = useIdentityStore(),
    pairs = ref<PairSummary[]>([]),
    invitation = ref<Invitation | null>(null)
  // Invitation secrets live only in this instance. Never use storage or logs.
  const incoming = ref(''),
    inviteHint = ref(
      '打开搭档发来的原邀请链接后，可在这里确认加入。刷新页面会丢失尚未使用的邀请，请重新打开原链接。',
    )
  const error = ref<{ code: string; message: string } | null>(null),
    notice = ref(''),
    loading = ref(false),
    busy = ref(false)
  let epoch = 0,
    listRequest = 0,
    sessionAccount = identity.account?.id
  let confirmedEntry: string | null = null
  const confirmingJoin = ref(false)
  watch(
    () => identity.sessionGeneration,
    () => {
      epoch++
      listRequest++
      confirmedEntry = null
      confirmingJoin.value = false
      pairs.value = []
      invitation.value = null
      error.value = null
      notice.value = ''
      loading.value = false
      busy.value = false
      if (sessionAccount) {
        incoming.value = ''
        inviteHint.value = '请重新打开搭档发来的原邀请链接。'
      }
      sessionAccount = identity.account?.id
    },
    { flush: 'sync' },
  )
  function captureInvite(fragment = window.location.hash) {
    if (!fragment.startsWith('#invite=')) return
    confirmingJoin.value = false
    window.history.replaceState(
      window.history.state,
      '',
      window.location.pathname + window.location.search,
    )
    const value = fragment.slice(8)
    if (/^tw_invite_[A-Za-z0-9_-]{1,118}$/.exec(value)?.[0] === value) {
      incoming.value = value
      inviteHint.value = '邀请已读取并从地址栏移除。请确认使用当前身份加入，加入后固定为角色 B。'
    } else {
      incoming.value = ''
      inviteHint.value = '邀请格式无法识别，请重新打开搭档发来的原链接。'
    }
  }
  function fail(cause: unknown) {
    const problem = cause instanceof ApiError ? cause : new ApiError(0, 'NETWORK_ERROR', true)
    if (problem.status === 401) {
      identity.expireSession()
      return
    }
    error.value = { code: problem.code, message: problem.message }
  }
  async function load() {
    if (!identity.authenticated) return
    const current = epoch,
      request = ++listRequest
    loading.value = true
    error.value = null
    try {
      const result = await pairApi.list()
      if (current === epoch && request === listRequest) {
        pairs.value = result
        if (
          invitation.value &&
          !result.some(
            (pair) =>
              pair.id === invitation.value?.id && pair.role === 'a' && pair.member_count === 1,
          )
        )
          invitation.value = null
        return true
      }
    } catch (cause) {
      if (current === epoch && request === listRequest) fail(cause)
    } finally {
      if (current === epoch && request === listRequest) loading.value = false
    }
  }
  function remember(pair: PairSummary) {
    listRequest++
    loading.value = false
    pairs.value = [...pairs.value.filter((item) => item.id !== pair.id), pair].sort((a, b) =>
      a.id.localeCompare(b.id),
    )
  }
  function takeConfirmedEntry(id: string) {
    const matches = confirmedEntry === id
    confirmedEntry = null
    return matches
  }
  async function issue(id?: string) {
    if (!identity.authenticated || busy.value) return null
    const current = epoch
    busy.value = true
    error.value = null
    notice.value = ''
    // A refresh result may be unknown; discard the old displayed capability now.
    if (id) invitation.value = null
    try {
      const result = id ? await pairApi.refresh(id) : await pairApi.create()
      if (current !== epoch) return null
      if (id && pairs.value.some((pair) => pair.id === id && pair.member_count === 2)) return id
      invitation.value = result
      notice.value = id ? '新邀请已生成，旧链接已失效。' : '房间已创建，请把邀请链接交给搭档。'
      remember({ id: result.id, role: 'a', member_count: 1 })
      if (!id) confirmedEntry = result.id
      return result.id
    } catch (cause) {
      if (current === epoch) {
        fail(cause)
        if (!(cause instanceof ApiError) || cause.status === 0 || cause.status >= 500)
          notice.value =
            '操作结果尚未确认。请先刷新房间列表，避免重复创建；邀请刷新结果不明时请重新生成。'
      }
      return null
    } finally {
      if (current === epoch) busy.value = false
    }
  }
  async function join() {
    if (!identity.authenticated || busy.value || !incoming.value) return null
    const current = epoch,
      token = incoming.value
    const active = () => current === epoch && token === incoming.value && identity.authenticated
    function joined(id: string) {
      remember({ id, role: 'b', member_count: 2 })
      confirmedEntry = id
      incoming.value = ''
      confirmingJoin.value = false
      notice.value = '加入成功，双方已就位。'
      return id
    }
    async function confirm() {
      const match = await pairApi.confirmJoin(token)
      if (!active()) return null
      if (match) return joined(match.id)
      confirmingJoin.value = false
      notice.value = '尚未确认加入目标房间。可使用当前身份和原邀请再次连接。'
      return null
    }
    busy.value = true
    error.value = null
    try {
      if (confirmingJoin.value) {
        notice.value = '正在确认加入结果…'
        return await confirm()
      }
      notice.value = '正在连接房间…'
      try {
        const result = await pairApi.join(token)
        return active() ? joined(result.id) : null
      } catch (cause) {
        if (!active()) return null
        if (
          cause instanceof ApiError &&
          cause.status > 0 &&
          cause.status < 500 &&
          cause.code !== 'INVALID_RESPONSE'
        )
          throw cause
        confirmingJoin.value = true
        notice.value = '网络不稳定，正在确认房间状态…'
        return await confirm()
      }
    } catch (cause) {
      if (active()) {
        fail(cause)
        if (current === epoch)
          notice.value = confirmingJoin.value ? '加入结果尚未确认，请恢复连接后核对原邀请。' : ''
      }
      return null
    } finally {
      if (current === epoch) busy.value = false
    }
  }
  return {
    pairs,
    invitation,
    inviteHint,
    error,
    notice,
    loading,
    busy,
    confirmingJoin,
    takeConfirmedEntry,
    hasIncomingInvite: computed(() => !!incoming.value),
    captureInvite,
    load,
    create: () => issue(),
    refresh: (id: string) => issue(id),
    join,
  }
})
