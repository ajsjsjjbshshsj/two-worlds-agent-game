import type { GameSnapshot, StarlineSurvey } from '../../types/game'

export type StarlineCue =
  | 'baffle'
  | 'reference'
  | 'sonar'
  | 'batch'
  | 'near'
  | 'far'
  | 'echo-verified'
  | 'survey-verified'
  | 'published'
  | 'installed'

export interface StarlineLiveView {
  scope: string
  version: number
  fresh: boolean
  scene: string
  echoVerified: boolean
  phase: StarlineSurvey['phase']
  segment: StarlineSurvey['segment']
  local:
    | { role: 'a'; baffle: string | null; marker: number | null }
    | { role: 'b'; shape: string; samples: number[] | null; near: boolean; far: boolean }
}

export function starlineLiveView(snapshot: GameSnapshot): StarlineLiveView | null {
  if (snapshot.script_id !== 'starline' || snapshot.script_version !== '1.2.0') return null
  const { starline_echo: echo, starline_survey: survey } = snapshot.personal
  if (!echo || !survey || echo.role !== snapshot.role || survey.role !== snapshot.role) return null
  const marker =
    survey.role === 'a'
      ? survey.markers.findIndex((entry) => entry.key === survey.selected_marker)
      : -1
  return {
    scope: JSON.stringify([snapshot.id, snapshot.pair_id, snapshot.role, snapshot.script_version]),
    version: snapshot.version,
    fresh: !snapshot.restored && !!(snapshot.from_realtime || snapshot.from_command),
    scene: snapshot.scene_id,
    echoVerified: echo.verified,
    phase: survey.phase,
    segment: survey.segment,
    local:
      echo.role === 'a'
        ? {
            role: 'a',
            baffle: echo.position,
            marker: marker < 0 ? null : marker,
          }
        : {
            role: 'b',
            shape: echo.shape,
            samples: echo.samples?.slice() ?? null,
            near: survey.near_done,
            far: survey.far_done,
          },
  }
}

export function starlineCue(
  previous: StarlineLiveView | null,
  next: StarlineLiveView | null,
): StarlineCue | undefined {
  if (
    !previous ||
    !next ||
    !next.fresh ||
    next.scope !== previous.scope ||
    next.version !== previous.version + 1
  )
    return
  if (
    previous.scene === 'survey' &&
    next.scene === 'boarding' &&
    previous.phase === 'published' &&
    next.phase === 'installed'
  )
    return 'installed'
  if (previous.scene !== 'survey' || next.scene !== 'survey') return
  if (!previous.echoVerified && next.echoVerified) return 'echo-verified'
  if (previous.phase !== 'published' && next.phase === 'published' && next.segment)
    return 'published'
  if (previous.phase !== 'verified' && next.phase === 'verified') return 'survey-verified'
  if (previous.local.role === 'a' && next.local.role === 'a') {
    if (previous.local.baffle !== next.local.baffle) return 'baffle'
    if (previous.local.marker !== next.local.marker) return 'reference'
  }
  if (previous.local.role === 'b' && next.local.role === 'b') {
    if (!previous.local.near && next.local.near) return 'near'
    if (!previous.local.far && next.local.far) return 'far'
    if (previous.phase === 'no_batch' && next.phase === 'collecting') return 'batch'
    if (
      previous.local.shape !== next.local.shape ||
      JSON.stringify(previous.local.samples) !== JSON.stringify(next.local.samples)
    )
      return 'sonar'
  }
}
