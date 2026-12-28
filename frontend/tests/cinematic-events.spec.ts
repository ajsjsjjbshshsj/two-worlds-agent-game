import { expect, it } from 'vitest'
import { cinematicEvents, cinematicShot } from '../src/3d/cutscenes/cinematic-events'
import { CutsceneScheduler } from '../src/3d/cutscenes/scheduler'
import { parseGame, type GameSnapshot } from '../src/types/game'
import { game } from './game-fixture'

it.each(['rail_join', 'homecoming', 'signal_lock', 'guide_ship'] as const)(
  'requires the confirmed %s milestone and the current role cue',
  (shot) => {
    const events = cinematicEvents.filter((event) => cinematicShot(event) === shot)
    expect(events).toHaveLength(2)
    for (const entry of events) {
      const source = parseGame(game())
      const snapshot: GameSnapshot = {
        ...source,
        script_id: entry.script_id,
        script_version: '1.2.0',
        role: entry.role,
        scene_id: entry.scene_id,
        version: 9,
        from_realtime: true,
        presentation: {
          ...source.presentation,
          cues: [{ id: entry.cue_id, alt_text: '共同剧情', assets: [] }],
        },
        public: {
          ...source.public,
          recap: {
            ...source.public.recap,
            milestones: [{ ...entry.milestone, version: 9, ordinal: 1, text: '已确认事件' }],
          },
        },
      }
      const scheduler = new CutsceneScheduler(cinematicEvents)
      scheduler.update({ ...snapshot, version: 8 }, 1)
      scheduler.update(snapshot, 1)
      expect(cinematicShot(scheduler.startNext()!.job)).toBe(shot)
      scheduler.dispose()

      const denied = new CutsceneScheduler(cinematicEvents)
      denied.update({ ...snapshot, version: 8 }, 1)
      denied.update(
        {
          ...snapshot,
          presentation: {
            ...snapshot.presentation,
            cues: events
              .filter((e) => e.role !== entry.role)
              .map((e) => ({ id: e.cue_id, alt_text: '搭档剧情', assets: [] })),
          },
        },
        1,
      )
      expect(denied.startNext()).toBeNull()
      denied.dispose()

      const wrongEnding = new CutsceneScheduler(cinematicEvents)
      wrongEnding.update({ ...snapshot, version: 8 }, 1)
      wrongEnding.update(
        {
          ...snapshot,
          public: {
            ...snapshot.public,
            recap: {
              ...snapshot.public.recap,
              milestones: [
                {
                  ...snapshot.public.recap.milestones[0]!,
                  subject_id: entry.script_id === 'starline' ? 'rescue_detour' : 'wait_tide',
                },
              ],
            },
          },
        },
        1,
      )
      expect(wrongEnding.startNext()).toBeNull()
      wrongEnding.dispose()

      const historical = new CutsceneScheduler(cinematicEvents)
      historical.update(snapshot, 1)
      expect(historical.startNext()).toBeNull()
      historical.dispose()
    }
  },
)
