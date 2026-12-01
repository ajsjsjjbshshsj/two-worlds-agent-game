import type { GameSnapshot } from '../../types/game'
import video from '../assets/lighthouse-study.webm?url'
import still from '../assets/lighthouse-study-poster.png?url'
import type { CutsceneDeclaration, CutsceneJob } from './scheduler'

const base = { script_id: 'lighthouse', script_version: '1.2.0' } as const
const roles = ['a', 'b'] as const
type Transition = NonNullable<CutsceneDeclaration['transition']>
interface Shot {
  title: string
  text: string
  moving?: true
  sound?: string
}
const shots = new Map<string, Shot>()
export const lighthouseCutscenes: CutsceneDeclaration[] = []

function add(
  entry: CutsceneDeclaration,
  title: string,
  text: string,
  moving?: true,
  sound?: string,
) {
  lighthouseCutscenes.push(entry)
  shots.set(entry.shot_id ?? entry.cue_id, { title, text, moving, sound })
}

const signal = (snapshot: GameSnapshot) => snapshot.personal.lighthouse_signal
const tide = (snapshot: GameSnapshot) => snapshot.personal.lighthouse_tide
const quality = (snapshot: GameSnapshot) =>
  snapshot.presentation.visual_state?.find(({ id }) => id === 'beam_quality')?.value
const receiver = 'b_receiver_setting'
function calibration(
  role: GameSnapshot['role'],
  step: string,
  text: string,
  transition: Transition,
) {
  add(
    {
      ...base,
      role,
      scene_id: 'calibration',
      shot_id: 'l03_' + step + '_' + role,
      cue_id: role === 'a' ? 'a_emitter_setting' : receiver,
      transition,
    },
    role === 'a' ? '守灯人 · 跨时信号' : '观测员 · 跨时信号',
    text,
  )
}
calibration('a', 'light', '发射器已切换光型。', {
  read: (snapshot) => {
    const pattern = snapshot.personal.devices.emitter?.pattern
    return signal(snapshot) && typeof pattern === 'string' ? pattern : undefined
  },
  accepts: (before) => before !== undefined,
})
calibration('b', 'light', '观测到清晰光束。', {
  read: (snapshot) => {
    const value = quality(snapshot)
    return signal(snapshot) && typeof value === 'string' ? value : undefined
  },
  accepts: (before, next) => before === 'blurred' && next === 'clear',
})
calibration('b', 'contrast', '前后光束对照已确认。', {
  read: (snapshot) => signal(snapshot)?.contrast_confirmed || undefined,
})

for (const role of roles) {
  const dialogue =
    role === 'a'
      ? { open: '观测端的挑战已抵达。', responded: '回信已发出。', verified: '观测端已核验回信。' }
      : {
          open: '挑战已发往灯塔。',
          responded: '守灯人的回信已抵达。',
          verified: '回信核验通过，可以锁定信号。',
        }
  for (const phase of ['open', 'responded', 'verified'] as const) {
    calibration(role, phase, dialogue[phase], {
      read: (snapshot) => {
        const current = signal(snapshot)
        return current?.phase === phase ? (current.challenge_id ?? undefined) : undefined
      },
    })
  }
  add(
    {
      ...base,
      role,
      scene_id: 'repair',
      cue_id: role + '_signal_locked',
      milestone: { kind: 'signal_locked', subject_id: 'signal_locked' },
    },
    '跨时信号已锁定',
    role === 'a' ? '灯塔与观测端已建立联络。' : '观测端已记录稳定信号。',
    true,
  )
  add(
    {
      ...base,
      role,
      scene_id: 'decision',
      cue_id: role + '_decision_ambience',
      milestone: { kind: 'route_confirmed', subject_id: 'route_confirmed' },
    },
    '航路已确认',
    role === 'a' ? '灯塔已收到航路确认。' : '观测端已完成航路确认。',
    true,
  )
  for (const ending of ['guide_now', 'wait_tide'] as const) {
    add(
      {
        ...base,
        role,
        scene_id: 'completed',
        cue_id: role + '_' + ending,
        milestone: { kind: 'game_completed', subject_id: ending },
      },
      ending === 'guide_now' ? '共同结局 · 立即引航' : '共同结局 · 等待潮汐',
      role === 'a' ? '守灯人与搭档已完成共同决定。' : '观测端与搭档已完成共同决定。',
    )
  }
}

add(
  {
    ...base,
    role: 'a',
    scene_id: 'repair',
    cue_id: 'a_clock_repaired',
    shot_id: 'l05_range_a',
    transition: { read: (snapshot) => tide(snapshot)?.range_id ?? undefined },
  },
  '守灯人 · 潮汐证据',
  '本人提交的潮汐范围已登记。',
)
add(
  {
    ...base,
    role: 'b',
    scene_id: 'repair',
    cue_id: 'b_scan_ready',
    shot_id: 'l05_scan_b',
    transition: {
      read: (snapshot) => {
        const current = tide(snapshot)
        return current?.powered ? (current.scan_id ?? undefined) : undefined
      },
    },
  },
  '观测员 · 潮汐扫描',
  '本次扫描已记录。',
  undefined,
  'scan_ready',
)
add(
  {
    ...base,
    role: 'b',
    scene_id: 'repair',
    cue_id: 'b_scan_ready',
    shot_id: 'l05_verify_b',
    transition: {
      read: (snapshot) => {
        const current = tide(snapshot)
        return current?.powered && current.phase === 'verified'
          ? (current.verification_id ?? undefined)
          : undefined
      },
    },
  },
  '观测员 · 定向复扫',
  '定向复扫已通过，可以确认航路。',
)

export function lighthouseShot(job: CutsceneJob) {
  const shot = shots.get(job.shot_id ?? job.cue_id)
  if (!shot) return null
  return {
    ...shot,
    video: shot.moving ? video : null,
    still,
    captions: shot.moving
      ? [
          { start: 0, end: 1.5, text: shot.text },
          { start: 1.5, end: 3, text: '可继续与搭档协作。' },
        ]
      : [],
  }
}
