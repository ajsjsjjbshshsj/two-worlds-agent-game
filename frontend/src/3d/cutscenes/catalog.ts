import type { GameSnapshot } from '../../types/game'
import clip from '../assets/track-study.webm?url'
import still from '../assets/track-study-poster.png?url'
import type { CutsceneDeclaration, CutsceneJob } from './scheduler'
import { lighthouseCutscenes, lighthouseShot } from './lighthouse'
import { cinematicEvents, cinematicShot } from './cinematic-events'
import { cinematicCandidate } from './cinematic-candidates'

const installation = {
  script_id: 'starline',
  script_version: '1.2.0',
  scene_id: 'boarding',
  milestone: { kind: 'rail_installed', subject_id: 'rail_installed' },
} as const

export const cutscenes: readonly CutsceneDeclaration[] = [
  { ...installation, role: 'a', cue_id: 'boarding_a_rail_connection' },
  { ...installation, role: 'b', cue_id: 'boarding_b_station_ambience' },
  ...lighthouseCutscenes,
  ...cinematicEvents.filter(
    (entry) => entry.cue_id.startsWith('completed_') && cinematicCandidate(cinematicShot(entry)),
  ),
]

interface CutsceneMedia {
  title: string
  video: string | null
  compatVideo?: string
  still: string
  altText?: string
  poster?: GameSnapshot['presentation']['background']
  audio?: GameSnapshot['presentation']['cues'][number]['assets'][number]
  audioInStill: boolean
  text: string
  captions: { start: number; end: number; text: string }[]
}

// Assets and their text are read only from the active personal projection.
// The bundled geometry clip contains no private content.
export function cutsceneMedia(snapshot: GameSnapshot, job: CutsceneJob): CutsceneMedia | null {
  if (
    snapshot.id !== job.save_id ||
    snapshot.script_id !== job.script_id ||
    snapshot.script_version !== job.script_version ||
    snapshot.role !== job.role ||
    snapshot.scene_id !== job.scene_id ||
    snapshot.version < job.accepted_version
  )
    return null
  const cue = snapshot.presentation.cues.find((entry) => entry.id === job.cue_id)
  if (!cue) return null
  const candidate = cinematicCandidate(cinematicShot(job))
  if (candidate) {
    const audio = cue.assets.find(
      (asset) =>
        (asset.kind === 'sfx' || asset.kind === 'narration') &&
        !snapshot.presentation.operation_sfx?.includes(asset.asset_id),
    )
    return { ...candidate, audio, audioInStill: false }
  }
  const poster =
    cue.assets.find((asset) => asset.kind === 'image') ?? snapshot.presentation.background
  if (job.script_id === 'lighthouse') {
    const shot = lighthouseShot(job)
    if (!shot) return null
    const audio = cue.assets.find(
      (asset) =>
        asset.kind === 'sfx' &&
        asset.asset_id === shot.sound &&
        !snapshot.presentation.operation_sfx?.includes(asset.asset_id),
    )
    return { ...shot, poster, audio, audioInStill: !!audio }
  }
  const audio = cue.assets.find((asset) => asset.kind === 'sfx' || asset.kind === 'narration')
  return {
    title: '导轨接通',
    video: clip,
    still,
    poster,
    audio,
    audioInStill: false,
    text: '导轨已接通。',
    captions: [
      { start: 0, end: 1.5, text: '导轨完成接合。' },
      { start: 1.5, end: 3, text: '双方可以继续下一步。' },
    ],
  }
}

export type { CutsceneMedia }
