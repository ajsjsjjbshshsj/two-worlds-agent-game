import type { GameSnapshot } from '../../types/game'

type Milestone = GameSnapshot['public']['recap']['milestones'][number]

interface CutsceneScope {
  readonly script_id: string
  readonly script_version: string
  readonly role: GameSnapshot['role']
  readonly scene_id: string
  readonly cue_id: string
  readonly shot_id?: string
}

type Token = string | true
interface Transition {
  readonly read: (snapshot: GameSnapshot) => Token | undefined
  readonly accepts?: (before: Token | undefined, next: Token) => boolean
}

export type CutsceneDeclaration = CutsceneScope &
  (
    | {
        readonly milestone: Readonly<Pick<Milestone, 'kind' | 'subject_id'>>
        readonly transition?: never
      }
    | { readonly transition: Transition; readonly milestone?: never; readonly shot_id: string }
  )

export interface CutsceneJob extends CutsceneScope {
  readonly save_id: string
  readonly accepted_version: number
  readonly key: string
}

export interface CutscenePlayback {
  readonly job: CutsceneJob
  readonly signal: AbortSignal
}

type Outcome = 'completed' | 'skipped' | 'failed'
type Blocker = 'background' | 'reduced-motion' | 'disconnected'
interface CutsceneResult {
  readonly job: CutsceneJob
  readonly outcome: Outcome | 'cancelled'
}

interface Baseline {
  scope: string
  version: number
  scene: string
  transitions: ReadonlyMap<string, Token>
}

// The owner supplies the current Game Store projection and session generation.
// The scheduler only coordinates presentation and has no command or media tools.
export class CutsceneScheduler {
  private previous: Baseline | null = null
  private sessionGeneration = -1
  private disposed = false
  private needsBaseline = false
  private blockers = new Set<Blocker>()
  private seen = new Set<string>()
  private queued: CutsceneJob[] = []
  private readonly tokens = new WeakMap<CutsceneJob, Token>()
  private current: { playback: CutscenePlayback; controller: AbortController } | null = null
  private lastResult: CutsceneResult | null = null
  private readonly declarations: readonly CutsceneDeclaration[]

  constructor(declarations: readonly CutsceneDeclaration[]) {
    this.declarations = declarations.map((entry) =>
      entry.transition
        ? { ...entry, transition: { ...entry.transition } }
        : { ...entry, milestone: { ...entry.milestone } },
    )
  }

  get state() {
    return {
      queued: this.queued.slice(),
      active: this.current?.playback ?? null,
      lastResult: this.lastResult,
    }
  }

  update(snapshot: GameSnapshot, sessionGeneration: number) {
    if (this.disposed || sessionGeneration < this.sessionGeneration) return
    const { id, pair_id, script_id, script_version, role, version, scene_id } = snapshot
    const authorized = new Set(snapshot.presentation.cues.map((cue) => cue.id))
    const eligible = this.declarations.filter(
      (entry) =>
        entry.script_id === script_id &&
        entry.script_version === script_version &&
        entry.role === role &&
        entry.scene_id === scene_id &&
        authorized.has(entry.cue_id),
    )
    const transitions = new Map<string, Token>()
    for (const entry of eligible) {
      if (!entry.transition) continue
      const token = entry.transition.read(snapshot)
      if (token !== undefined) transitions.set(entry.shot_id, token)
    }
    const next = {
      scope: JSON.stringify([id, pair_id, script_id, script_version, role]),
      version,
      scene: scene_id,
      transitions,
    }
    const old = this.previous
    const blocked = this.blockers.size > 0
    if (!old || old.scope !== next.scope || sessionGeneration !== this.sessionGeneration) {
      this.sessionGeneration = sessionGeneration
      this.previous = next
      this.needsBaseline = blocked
      this.cancelQueue()
      this.lastResult = null
      return
    }
    if (version < old.version) return
    const baselining = this.needsBaseline
    this.needsBaseline = blocked
    if (version === old.version) return
    this.previous = next

    const continuous =
      !snapshot.restored &&
      (snapshot.from_command || snapshot.from_realtime) &&
      version === old.version + 1
    if (old.scene !== scene_id || !continuous) this.cancelQueue()
    if (old.scene !== scene_id) this.lastResult = null
    if (blocked || baselining || !continuous) return

    const eligibleNow = (job: CutsceneJob) => {
      const token = this.tokens.get(job)
      return (
        authorized.has(job.cue_id) &&
        (token === undefined || (job.shot_id && transitions.get(job.shot_id) === token))
      )
    }
    this.queued = this.queued.filter(eligibleNow)
    if (this.current && !eligibleNow(this.current.playback.job)) this.endCurrent('cancelled')

    const milestones = snapshot.public.recap.milestones.filter((event) => event.version === version)
    const matched = new Map<string, { entry: CutsceneDeclaration; token?: Token }>()
    for (const entry of eligible) {
      const shot = entry.shot_id ?? entry.cue_id
      if (entry.transition) {
        const before = old.transitions.get(shot)
        const token = transitions.get(shot)
        if (
          token !== undefined &&
          before !== token &&
          (entry.transition.accepts?.(before, token) ?? true)
        )
          matched.set(shot, { entry, token })
      } else if (
        milestones.some(
          (event) =>
            event.kind === entry.milestone.kind && event.subject_id === entry.milestone.subject_id,
        )
      )
        matched.set(shot, { entry })
    }
    // Versions advance monotonically. Shot IDs order entries within a version.
    for (const shot of [...matched.keys()].sort()) {
      const { entry, token } = matched.get(shot)!
      const key = JSON.stringify([id, script_id, script_version, role, version, shot])
      if (this.seen.has(key)) continue
      this.seen.add(key)
      const job = Object.freeze({
        key,
        save_id: id,
        script_id,
        script_version,
        role,
        scene_id,
        accepted_version: version,
        cue_id: entry.cue_id,
        ...(entry.shot_id ? { shot_id: entry.shot_id } : {}),
      })
      if (token !== undefined) this.tokens.set(job, token)
      this.queued.push(job)
    }
  }

  startNext(): CutscenePlayback | null {
    if (this.disposed || this.current || this.blockers.size) return null
    const job = this.queued.shift()
    if (!job) return null
    const controller = new AbortController()
    const playback = Object.freeze({ job, signal: controller.signal })
    this.current = { playback, controller }
    this.lastResult = null
    return playback
  }

  finish(playback: CutscenePlayback, outcome: Outcome): boolean {
    if (this.current?.playback !== playback) return false
    this.endCurrent(outcome)
    return true
  }

  setBlocked(reason: Blocker, active: boolean) {
    if (this.disposed) return
    if (active) {
      this.blockers.add(reason)
      this.needsBaseline = true
      this.cancelQueue()
    } else {
      this.blockers.delete(reason)
    }
  }

  dispose() {
    this.disposed = true
    this.cancelQueue()
    this.previous = null
    this.lastResult = null
    this.seen.clear()
  }

  private cancelQueue() {
    this.queued = []
    this.endCurrent('cancelled')
  }

  private endCurrent(outcome: CutsceneResult['outcome']) {
    const current = this.current
    if (!current) return
    // Invalidate the handle before abort listeners can report a late result.
    this.current = null
    this.lastResult = { job: current.playback.job, outcome }
    if (outcome !== 'completed') current.controller.abort()
  }
}
