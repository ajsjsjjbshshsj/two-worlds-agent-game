import { defineStore } from 'pinia'
import { computed, onScopeDispose, ref, watch } from 'vue'
import { useIdentityStore } from './identity'
import { gameApi, type Command } from '../services/game'
import { ApiError } from '../services/http'
import { privateSessionLease } from '../services/session-sync'
import { createSaveRecovery, type SyncStatus } from '../services/save-recovery'
import {
  canPersistCommand,
  forgetPending,
  markPendingSent,
  pendingScope,
  readPending,
  savePending,
  type PendingScope,
} from '../services/pending'
import {
  validParameter,
  type Beat,
  type EchoCommand,
  type GameSnapshot,
  type SignalCommand,
  type SurveyCommand,
  type TideCommand,
} from '../types/game'

function sameSave(a: GameSnapshot, b: GameSnapshot) {
  return (
    a.id === b.id &&
    a.pair_id === b.pair_id &&
    a.role === b.role &&
    a.script_id === b.script_id &&
    a.script_version === b.script_version
  )
}

export const useGameStore = defineStore('game', () => {
  const identity = useIdentityStore(),
    snapshot = ref<GameSnapshot | null>(null),
    busy = ref(false),
    loading = ref(false),
    error = ref(''),
    pending = ref<Command | null>(null),
    pendingState = ref<
      | 'idle'
      | 'prepared'
      | 'sending'
      | 'unknown'
      | 'checking'
      | 'missing'
      | 'accepted'
      | 'rejected'
      | 'unavailable'
    >('idle'),
    pendingNotice = ref(''),
    persisted = ref<PendingScope | null>(null),
    recovered = ref(false),
    requiredVersion = ref(-1),
    realtime = ref<SyncStatus>('idle'),
    confirmed = ref(false),
    canAct = computed(
      () =>
        (realtime.value === 'idle' || confirmed.value) &&
        (snapshot.value?.version ?? -1) >= requiredVersion.value,
    ),
    canResubmit = computed(() => {
      const command = pending.value,
        save = snapshot.value
      return !!(
        recovered.value &&
        command &&
        save &&
        pendingState.value === 'missing' &&
        save.version === command.expected_version &&
        save.available_actions.some(
          (action) =>
            action.kind === command.kind && validArgs(action.parameters, command.args, true),
        )
      )
    })
  let generation = 0,
    readNumber = 0
  let openedSave: string | null = null
  let recovery: ReturnType<typeof createSaveRecovery> | undefined
  let restoredJournal = false
  let receiptController: AbortController | undefined
  let nextReceiptCheck = 0
  let remainingReceiptChecks = 0
  function reset() {
    generation++
    readNumber++
    recovery?.stop()
    recovery = undefined
    openedSave = null
    restoredJournal = false
    receiptController?.abort()
    receiptController = undefined
    nextReceiptCheck = 0
    remainingReceiptChecks = 0
    realtime.value = 'idle'
    confirmed.value = false
    snapshot.value = null
    pending.value = null
    persisted.value = null
    recovered.value = false
    pendingState.value = 'idle'
    pendingNotice.value = ''
    requiredVersion.value = -1
    busy.value = false
    loading.value = false
    error.value = ''
  }
  watch(() => identity.sessionGeneration, reset, { flush: 'sync' })
  onScopeDispose(reset)

  async function open(id: string) {
    if (!identity.authenticated) return
    if (openedSave === id && realtime.value === 'blocked') return
    if (openedSave !== id) {
      reset()
      openedSave = id
    }
    if (recovery) return recovery.open()
    const g = generation
    const accountId = identity.account?.id
    const session = privateSessionLease()
    const current = () =>
      g === generation && identity.authenticated && identity.account?.id === accountId && session()
    if (!current()) return
    realtime.value = 'connecting'
    recovery = createSaveRecovery(id, {
      current,
      verify: async () => {
        // Recovery gates commands until confirmation. Keep its lease alive so
        // the server can still authenticate a bounded fallback handshake.
        await identity.verifySession(false, { suspendAccess: false })
        if (!identity.authenticated) return false
        // A transport failure is not a revoked account. Recovery must not
        // expire the session or treat it as a 4401 denial.
        if (identity.verificationUnavailable) return 'unavailable' as const
        return true
      },
      read: (signal) => load(id, signal),
      hasSnapshot: () => snapshot.value?.id === id,
      accept: (next, initial) => {
        if (!snapshot.value || !sameSave(snapshot.value, next)) return false
        return accept(next, { from_realtime: true, ...(initial ? { restored: true } : {}) })
      },
      status: (state, ready) => {
        realtime.value = state
        confirmed.value = ready
        if (state === 'paused' && receiptController) {
          receiptController.abort()
          receiptController = undefined
          pendingState.value = 'unknown'
          pendingNotice.value = '核对已暂停，回到游戏后可继续。'
        }
        if (ready) checkRestored()
      },
      denied: (code) => {
        blockAccess()
        if (code === 4401) void identity.verifySession()
      },
    })
    await recovery.open()
  }
  function blockAccess() {
    const id = openedSave
    reset()
    openedSave = id
    realtime.value = 'blocked'
  }
  function accept(
    next: GameSnapshot,
    metadata: Partial<Pick<GameSnapshot, 'from_realtime' | 'from_command' | 'restored'>> = {},
  ) {
    const version = snapshot.value?.version ?? -1
    if (next.version > version) snapshot.value = { ...next, ...metadata }
    return next.version >= version
  }
  async function restoreJournal(scope: PendingScope) {
    const g = generation
    const found = await readPending(scope)
    if (g !== generation || !identity.authenticated || !snapshot.value) return
    if (found.status === 'ready') {
      pending.value = found.record.command
      persisted.value = scope
      recovered.value = true
      pendingState.value = found.record.phase === 'prepared' ? 'prepared' : 'unknown'
      pendingNotice.value =
        found.record.phase === 'prepared'
          ? '原操作已在本机保存，尚未标记发送。'
          : '已恢复本机待确认操作，正在等待服务器回执。'
      nextReceiptCheck = 0
      remainingReceiptChecks = 3
      checkRestored()
    } else if (found.status !== 'empty') {
      pendingState.value = 'unavailable'
      pendingNotice.value =
        found.status === 'unavailable'
          ? '无法读取本机待确认记录。请检查存储权限并核对当前进度。'
          : '本机待确认记录已损坏或过期，无法据此确认原操作。请核对当前进度。'
    }
  }
  function checkRestored() {
    if (
      recovered.value &&
      remainingReceiptChecks > 0 &&
      ['unknown', 'prepared', 'missing'].includes(pendingState.value) &&
      Date.now() >= nextReceiptCheck &&
      canQueryPending()
    ) {
      remainingReceiptChecks--
      void queryPending()
    }
  }
  async function clearPending(state: 'accepted' | 'rejected' | 'unavailable', message: string) {
    const command = pending.value
    const g = generation
    const cleared =
      !persisted.value || !command || (await forgetPending(persisted.value, command.request_id))
    if (g !== generation) return
    pendingNotice.value = cleared ? message : message + ' 本机记录未能清除。'
    pending.value = null
    persisted.value = null
    recovered.value = false
    pendingState.value = state
  }
  function canQueryPending() {
    return (
      persisted.value &&
      identity.authenticated &&
      !busy.value &&
      !receiptController &&
      !document.hidden &&
      navigator.onLine
    )
  }
  async function queryPending() {
    const s = snapshot.value,
      command = pending.value
    if (!s || !command || !canQueryPending()) return
    const g = generation
    const controller = new AbortController()
    receiptController = controller
    nextReceiptCheck = Date.now() + 15000
    pendingState.value = 'checking'
    pendingNotice.value = '正在向服务器核对原操作回执。'
    try {
      const version = await gameApi.receipt(s.id, command, controller.signal)
      if (g !== generation || controller.signal.aborted) return
      if (version === null) {
        pendingState.value = 'missing'
        pendingNotice.value = '暂未查到回执，原操作可能仍在处理。可继续核对原 UUID。'
        return
      }
      requiredVersion.value = version
      await clearPending('accepted', '服务器已确认原操作。')
      if (g !== generation) return
      if ((snapshot.value?.version ?? -1) < version) {
        if (recovery) void recovery.open()
        else void load(s.id)
      }
    } catch (e) {
      if (g !== generation || controller.signal.aborted) return
      if (e instanceof ApiError && e.status === 401) {
        identity.expireSession()
        return
      }
      if (e instanceof ApiError && (e.status === 403 || e.status === 404)) {
        blockAccess()
        return
      }
      pendingState.value = 'unknown'
      pendingNotice.value = '暂时无法核对回执，已保留原 UUID。'
    } finally {
      if (receiptController === controller) receiptController = undefined
    }
  }
  function failure(cause: unknown) {
    const p = cause instanceof ApiError ? cause : new ApiError(0, 'NETWORK_ERROR', true)
    if (p.status === 401) identity.expireSession()
    error.value =
      p.code === 'VERSION_CONFLICT'
        ? '进度已变化，请重新读取，再确认操作。'
        : ((
            {
              POWER_BUDGET_EXCEEDED: '设备总功率超过预算，请重新分配能源。',
              WRONG_TRACK: '当前轨道与已确认信号不符，请与搭档核对。',
              SIGNAL_UNAVAILABLE: '信号灯当前无电，不能确认灯号。',
              SIGNAL_NOT_CONFIRMED: '请等待列车端确认灯号，再选择接车轨道。',
              STATION_SIGNAL_NOT_CROSSCHECKED: '请站台端先完成遮光与信号对照。',
              STATION_SIGNAL_MISMATCH: '遮光后的灯光节拍与刻痕不符，请重新核对。',
              PLATFORM_CLEARANCE_FAILED: '轮缘间隙不合格，请重新检查轨道对位。',
              DISPATCH_NOT_READY: '接车需要引擎和信号灯开启，并关闭声呐。',
              ENDING_UNAVAILABLE: '当前还不能进行共同选择。',
              SAVE_COMPLETED: '本次故事已经完成，不能再修改结果。',
              SIGNAL_UNSTABLE: '信号尚未稳定，请交流当前观察并调整设备。',
              CLOCK_UNPOWERED: '时钟已断电，请让观测站恢复灯塔供电。',
              CLOCK_SUPPLY_UNSTABLE: '齿轮尚未稳定，请核对供电档位。',
              CLOCK_ALIGNMENT_WRONG: '复位位置不对，请重新查看齿轮上的刻线。',
              CLOCK_NOT_CALIBRATED: '请先在稳流供电下完成机械校准。',
              TIDE_NO_OVERLAP: '两份证据没有重合窗口，换一种扫描再试。',
              TIDE_OVERLAP_AMBIGUOUS: '仍有多个可能窗口，请提高扫描分辨率。',
              TIDE_RESCAN_FAILED: '定向复扫无法确认全程畅通，请核对供电、档案和扫描方式。',
              ECHO_BAFFLE_UNAVAILABLE: '请先打开东侧回声闸，再调整挡片。',
              ECHO_PROFILE_UNREADABLE: '回波不可读。请核对声呐和引擎，并与搭档检查回声通道。',
              ECHO_PROFILE_REFLECTION: '宽散反射掩盖了轨道回声，请让搭档调整反射条件后重试。',
              ECHO_PROFILE_ALREADY_VERIFIED: '轨道回声已复核，原记录已保存在存档中。',
              TRACK_SURVEY_NOT_READY: '请先复核回声，再确认当前东闸、挡片与勘测供电。',
              TRACK_REFERENCE_UNSUITABLE: '该标记不适合作参照，请查看站台维修图后重选。',
              TRACK_SAMPLE_UNREADABLE: '近端反光使读数不可用，请换取景。',
              TRACK_NEAR_REQUIRED: '请先在当前批次完成近端测量。',
              TRACK_REFERENCE_REQUIRED: '请站台端设置参照标记，再取远端读数。',
              TRACK_NO_OVERLAP: '两份测量没有交集，请重开批次并核对取景。',
              TRACK_OVERLAP_AMBIGUOUS: '两份测量有多个共同候选，请与搭档核对标记后重测。',
              TRACK_POSITION_UNCONFIRMED: '当前交集无法确认真实断轨，请与搭档核对标记后重测。',
              TRACK_NOT_SCANNED: '请等待列车端正式发布施工位置。',
              PUZZLE_COMPLETE: '该步骤已完成。',
              ECHO_REPLY_WRONG: '回信节拍不匹配，请核对后重试。',
              ECHO_STAGE_MISMATCH: '当前挑战尚未到达此阶段，请核对双方进度。',
              EVIDENCE_STALE: '当前证据已失效，请读取最新进度。',
              ROLE_FORBIDDEN: '当前角色不能执行这项操作。',
              ACTION_UNAVAILABLE: '当前场景暂不可执行此行动。',
            } as Record<string, string>
          )[p.code] ??
          (p.status === 422
            ? '操作未被接受，请检查当前条件和参数；已确认的状态保持不变。'
            : p.message))
    return p
  }
  async function load(id: string, signal?: AbortSignal): Promise<boolean> {
    if (!identity.authenticated) return false
    const old = snapshot.value
    if (old && old.id !== id) reset()
    else if (busy.value && !signal) return false
    const g = generation,
      n = ++readNumber
    if (!signal || !snapshot.value) loading.value = true
    if (!signal || !pending.value) error.value = ''
    try {
      const next = await gameApi.read(id, signal)
      if (signal?.aborted || g !== generation || n !== readNumber) return false
      if (
        next.id !== id ||
        (old && old.id === id && (next.version < old.version || !sameSave(old, next)))
      )
        throw new ApiError(200, 'INVALID_RESPONSE', false)
      const current = accept(next, signal ? { restored: true } : {})
      if (openedSave === id && current && identity.account) {
        if (!restoredJournal) {
          restoredJournal = true
          await restoreJournal(pendingScope(identity.account.id, next))
        } else checkRestored()
      }
      return current
    } catch (e) {
      if (!signal?.aborted && g === generation && n === readNumber) {
        const denied = e instanceof ApiError && [401, 403, 404].includes(e.status)
        if (!signal || !pending.value || denied) failure(e)
        if (signal && denied && e.status !== 401) blockAccess()
      }
      return false
    } finally {
      if (g === generation && n === readNumber) loading.value = false
    }
  }
  function validArgs(
    parameters: GameSnapshot['available_actions'][number]['parameters'],
    args: Record<string, unknown>,
    choices = false,
  ) {
    return (
      Object.keys(args).length === parameters.length &&
      parameters.every((p) => (!choices || p.choices.length > 0) && validParameter(p, args[p.id]))
    )
  }
  function submitSignal(kind: SignalCommand, challengeId: string | null, beats?: [Beat, Beat]) {
    const signal = snapshot.value?.personal.lighthouse_signal
    if (!signal?.commands.includes(kind) || signal.challenge_id !== challengeId) return
    if (kind === 'mark_beam_change' || kind === 'confirm_beam_contrast')
      return submitAction(kind, {}, kind)
    if (kind === 'send_echo_request')
      return submitAction(kind, { replace_challenge_id: signal.challenge_id }, kind)
    if (!signal.challenge_id) return
    if (kind === 'return_echo_reply') {
      if (beats) return submitAction(kind, { challenge_id: signal.challenge_id, beats }, kind)
      return
    }
    return submitAction(kind, { challenge_id: signal.challenge_id }, kind)
  }
  function submitTide(kind: TideCommand, choice?: string) {
    const tide = snapshot.value?.personal.lighthouse_tide
    if (!tide?.commands.includes(kind)) return
    switch (kind) {
      case 'stabilize_supply':
      case 'scan_tide_sweep':
        if (choice) return submitAction(kind, { mode: choice }, kind)
        break
      case 'align_clock_index':
        if (choice) return submitAction(kind, { position: choice }, kind)
        break
      case 'inspect_tide_record':
        if (tide.records?.some((record) => record.key === choice))
          return submitAction(kind, { record_key: choice }, kind)
        break
      case 'submit_tide_range':
        if (tide.reading_id) return submitAction(kind, { reading_id: tide.reading_id }, kind)
        break
      case 'verify_tide_sweep':
        if (tide.range_id && tide.scan_id)
          return submitAction(kind, { range_id: tide.range_id, scan_id: tide.scan_id }, kind)
        break
      case 'confirm_route':
        if (tide.verification_id)
          return submitAction(kind, { verification_id: tide.verification_id }, kind)
    }
  }
  function submitEcho(kind: EchoCommand, position?: string) {
    const echo = snapshot.value?.personal.starline_echo
    if (echo?.role === 'a' && kind === 'set_echo_baffle' && echo.commands.includes(kind)) {
      if (echo.options.some((option) => option.position === position))
        return submitAction(kind, { position }, kind)
    }
    if (echo?.role === 'b' && kind === 'capture_echo_profile' && echo.commands.includes(kind))
      return submitAction(kind, {}, kind)
  }
  function submitSurvey(kind: SurveyCommand, choice?: string | null) {
    const survey = snapshot.value?.personal.starline_survey
    if (!survey?.commands.includes(kind)) return
    if (survey.role === 'a') {
      if (
        kind === 'mark_track_reference' &&
        (choice === null || survey.markers.some((marker) => marker.key === choice))
      )
        return submitAction(kind, { marker_key: choice }, kind)
      if (kind === 'install_rail' && survey.segment)
        return submitAction(kind, { segment: survey.segment }, kind)
      return
    }
    switch (kind) {
      case 'start_track_survey':
        return submitAction(kind, { replace_batch_id: survey.batch_id }, kind)
      case 'take_track_sample': {
        const near = survey.near_options.some((option) => option.key === choice)
        const far = survey.far_options.some((option) => option.key === choice)
        if (survey.batch_id && (near || far))
          return submitAction(
            kind,
            {
              survey_batch_id: survey.batch_id,
              sample_type: near ? 'near' : 'far',
              aim: choice,
            },
            kind,
          )
        break
      }
      case 'verify_track_samples':
        if (survey.batch_id && survey.reference_id && survey.near && survey.far)
          return submitAction(
            kind,
            {
              survey_batch_id: survey.batch_id,
              reference_id: survey.reference_id,
              near_sample_id: survey.near.id,
              far_sample_id: survey.far.id,
            },
            kind,
          )
        break
      case 'scan_track':
        if (survey.verification_id)
          return submitAction(kind, { verification_id: survey.verification_id }, kind)
    }
  }
  function submit(actionId: string, args: Record<string, unknown>) {
    return submitAction(actionId, args)
  }
  function submitTalk(question: string) {
    const trimmed = question.trim()
    const action = snapshot.value?.available_actions.find((entry) => entry.kind === 'talk')
    if (action && trimmed && validArgs(action.parameters, { question: trimmed }))
      return submitAction('talk', { question: trimmed }, 'talk')
  }
  async function submitAction(
    actionId: string,
    args: Record<string, unknown>,
    puzzleKind?: SignalCommand | TideCommand | EchoCommand | SurveyCommand | 'talk',
  ) {
    const s = snapshot.value,
      account = identity.account
    if (
      !s ||
      !account ||
      !identity.authenticated ||
      !canAct.value ||
      busy.value ||
      loading.value ||
      pending.value
    )
      return
    const action = s.available_actions.find((a) => a.id === actionId)
    if (!puzzleKind && (!action || !validArgs(action.parameters, args))) {
      error.value = '请使用当前可用行动并填写合法参数。'
      return
    }
    const command: Command = {
      request_id: crypto.randomUUID(),
      expected_version: s.version,
      kind: puzzleKind ?? action!.kind,
      args: structuredClone(args),
    }
    const scope = pendingScope(account.id, s)
    const eligible =
      !puzzleKind &&
      !!action &&
      canPersistCommand(command) &&
      validArgs(action.parameters, args, true)
    if (eligible) {
      const g = generation
      busy.value = true
      const outcome = await savePending(scope, command)
      if (g !== generation) return
      if (outcome === 'existing') {
        await restoreJournal(scope)
        if (g !== generation) return
        busy.value = false
        checkRestored()
        return
      }
      busy.value = false
      if (outcome !== 'saved') {
        pendingState.value = 'unavailable'
        pendingNotice.value =
          outcome === 'full'
            ? '本机待确认记录已达上限，本次操作未发送。请先处理已有记录。'
            : '本机无法保存待确认记录，本次操作未发送。请检查存储权限或空间。'
        return
      }
      persisted.value = scope
    }
    pending.value = command
    pendingState.value = 'prepared'
    pendingNotice.value = eligible
      ? '操作已保存，尚未发送。'
      : '此操作仅在本页保留，刷新后无法自动确认。'
    await send()
  }
  async function send(reconciliation = false) {
    const s = snapshot.value,
      command = pending.value
    if (
      !s ||
      !command ||
      !identity.authenticated ||
      !canAct.value ||
      busy.value ||
      loading.value ||
      receiptController
    )
      return
    const g = generation
    const liveCommand = !reconciliation && !recovered.value
    const firstAttempt = pendingState.value === 'prepared'
    busy.value = true
    try {
      if (persisted.value) {
        const marked = await markPendingSent(persisted.value, command)
        if (g !== generation) return
        if (!marked) {
          pendingNotice.value = '本机记录已变化或无法标记，本次未发送。可核对原操作或清除本机记录。'
          return
        }
        if (!canAct.value || !identity.authenticated || (reconciliation && !canResubmit.value)) {
          pendingNotice.value = '同步或可用操作已变化，本次未发送。原 UUID 已保留。'
          return
        }
      }
      error.value = ''
      pendingState.value = 'sending'
      pendingNotice.value = persisted.value
        ? '正在等待服务器回执。'
        : '此操作仅在本页保留，刷新后无法自动确认。'
      const { snapshot: next, duplicate, acceptedVersion } = await gameApi.submit(s.id, command)
      if (g !== generation) return
      const current = snapshot.value
      if (!current || !sameSave(s, next) || !sameSave(current, next) || next.version < s.version)
        throw new ApiError(200, 'INVALID_RESPONSE', false)
      const fresh = liveCommand && !duplicate && acceptedVersion === next.version && canAct.value
      if (next.version > current.version) {
        // A same-page retry can be the server's first acceptance. Preserve its
        // confirmed sound, but reserve the 3D command marker for first attempts.
        if (fresh && next.version === current.version + 1)
          accept(next, firstAttempt ? { from_command: true } : {})
        else {
          const { audio_events: _events, ...state } = next
          accept(state, { restored: true })
        }
      } else if (
        fresh &&
        next.version === current.version &&
        current.from_realtime &&
        !current.restored &&
        next.audio_events?.length
      ) {
        // The socket already delivered this version. Add only the command's
        // validated operation sounds and keep the original scene delivery metadata.
        snapshot.value = { ...current, audio_events: next.audio_events }
      }
      await clearPending('accepted', '服务器已确认原操作。')
    } catch (e) {
      if (g === generation) {
        const p = failure(e)
        if (g !== generation) return
        if (
          p.code !== 'INVALID_RESPONSE' &&
          ([400, 409, 422].includes(p.status) ||
            p.code === 'NARRATIVE_BUDGET_EXCEEDED' ||
            p.code === 'NARRATIVE_CONSENT_CHANGED')
        ) {
          const conflict = p.code === 'VERSION_CONFLICT'
          if (conflict)
            requiredVersion.value = Math.max(requiredVersion.value, command.expected_version + 1)
          await clearPending(
            'rejected',
            conflict
              ? '存档版本已变化，原操作未执行。请核对最新进度后重新选择操作。'
              : '服务器明确拒绝了这次操作。',
          )
          if (conflict && g === generation) void recovery?.open()
        } else {
          pendingState.value = 'unknown'
          pendingNotice.value = persisted.value
            ? '操作结果未知，原 UUID 已保留。'
            : '操作结果未知，仅可在本页确认。'
          error.value += ' 操作结果未知；可手动确认同一请求，勿重新提交其他操作。'
        }
      }
    } finally {
      if (g === generation) busy.value = false
    }
  }
  function retry() {
    return recovered.value ? queryPending() : send()
  }
  function resubmit() {
    if (canResubmit.value) return send(true)
  }
  async function discardPending() {
    if (!pending.value || busy.value || receiptController) return
    const g = generation
    busy.value = true
    await clearPending('unavailable', '已停止本机核对。服务器操作结果仍未确认，请核对当前进度。')
    if (g === generation) busy.value = false
  }
  return {
    snapshot,
    busy,
    loading,
    error,
    pending,
    pendingState,
    pendingNotice,
    persisted,
    recovered,
    canResubmit,
    realtime,
    canAct,
    open,
    load,
    submit,
    submitTalk,
    submitSignal,
    submitTide,
    submitEcho,
    submitSurvey,
    retry,
    resubmit,
    discardPending,
    reset,
  }
})
