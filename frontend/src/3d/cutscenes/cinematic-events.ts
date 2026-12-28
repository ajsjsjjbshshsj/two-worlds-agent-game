import type { CutsceneDeclaration } from './scheduler'

type ConfirmedEvent = Extract<CutsceneDeclaration, { milestone: object }>
type ShotId = 'rail_join' | 'homecoming' | 'signal_lock' | 'guide_ship'

const roles = ['a', 'b'] as const
const events = roles.flatMap((role): { shot: ShotId; event: ConfirmedEvent }[] => [
  {
    shot: 'rail_join',
    event: {
      script_id: 'starline',
      script_version: '1.2.0',
      role,
      scene_id: 'boarding',
      cue_id: role === 'a' ? 'boarding_a_rail_connection' : 'boarding_b_station_ambience',
      milestone: { kind: 'rail_installed', subject_id: 'rail_installed' },
    },
  },
  {
    shot: 'homecoming',
    event: {
      script_id: 'starline',
      script_version: '1.2.0',
      role,
      scene_id: 'completed',
      cue_id: `completed_${role}_return_station_${role}`,
      milestone: { kind: 'game_completed', subject_id: 'return_station' },
    },
  },
  {
    shot: 'signal_lock',
    event: {
      script_id: 'lighthouse',
      script_version: '1.2.0',
      role,
      scene_id: 'repair',
      cue_id: role + '_signal_locked',
      milestone: { kind: 'signal_locked', subject_id: 'signal_locked' },
    },
  },
  {
    shot: 'guide_ship',
    event: {
      script_id: 'lighthouse',
      script_version: '1.2.0',
      role,
      scene_id: 'completed',
      cue_id: role + '_guide_now',
      milestone: { kind: 'game_completed', subject_id: 'guide_now' },
    },
  },
])

export const cinematicEvents = events.map(({ event }) => event)

export function cinematicShot(
  scope: Pick<CutsceneDeclaration, 'script_id' | 'script_version' | 'role' | 'scene_id' | 'cue_id'>,
) {
  return events.find(
    ({ event }) =>
      event.script_id === scope.script_id &&
      event.script_version === scope.script_version &&
      event.role === scope.role &&
      event.scene_id === scope.scene_id &&
      event.cue_id === scope.cue_id,
  )?.shot
}
