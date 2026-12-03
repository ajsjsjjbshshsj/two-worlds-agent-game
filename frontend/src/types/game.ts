import { isRecord } from '../services/http'
import { date, identifier, invalidResponse, list, parseEntry, type SaveEntry } from './resources'
export type Scalar = string | number | boolean
export type ParameterValue = Scalar | null
export interface Parameter {
  id: string
  value_type: 'boolean' | 'integer' | 'string'
  choices: Scalar[]
  max_length: number | null
  nullable?: true
}
export interface Action {
  id: string
  kind: string
  parameters: Parameter[]
}
export interface DialogueTurn {
  question: string
  answer: string
  mode: 'demo' | 'provider' | 'fallback'
  created_at: string
}
export interface NpcView {
  name: string
  can_talk: boolean
  hints: { level: number; text: string }[]
}
export interface ImageRef {
  asset_id: string
  kind: 'image' | 'ambience' | 'sfx' | 'narration'
  alt_text: string
  transcript: string | null
}
export interface OperationAudioEvent {
  accepted_version: number
  cue_id: string
  asset_id: string
}
const signalPhases = ['idle', 'invalidated', 'open', 'responded', 'verified', 'locked'] as const
const signalCommands = [
  'mark_beam_change',
  'confirm_beam_contrast',
  'send_echo_request',
  'return_echo_reply',
  'verify_echo_reply',
  'lock_signal',
] as const
export type SignalCommand = (typeof signalCommands)[number]
export type Beat = 'short' | 'long'
const tideRoles = {
  stabilize_supply: 'b',
  align_clock_index: 'a',
  inspect_tide_record: 'a',
  submit_tide_range: 'a',
  scan_tide_sweep: 'b',
  verify_tide_sweep: 'b',
  confirm_route: 'b',
} as const
export type TideCommand = keyof typeof tideRoles
const tidePhases = [
  'wait_repair',
  'wait_power',
  'collecting',
  'ready_for_rescan',
  'verified',
  'confirmed',
] as const

export interface LighthouseTide {
  phase: (typeof tidePhases)[number]
  commands: TideCommand[]
  powered: boolean
  calibrated: boolean
  status: string
  records?: { key: string; label: string }[]
  reading_id: string | null
  reading?: string
  submitted?: string
  range_id: string | null
  scan_id: string | null
  scan?: string
  verification_id: string | null
  stale: boolean
}

export type EchoCommand = 'set_echo_baffle' | 'capture_echo_profile'
const echoShapes = ['reflection', 'track_peak', 'unreadable'] as const

export type StarlineEcho =
  | {
      role: 'a'
      verified: boolean
      commands: 'set_echo_baffle'[]
      position: string
      options: { position: string; label: string }[]
      maintenance_hint: string | null
    }
  | {
      role: 'b'
      verified: boolean
      commands: 'capture_echo_profile'[]
      shape: (typeof echoShapes)[number]
      readout: string
      samples: number[] | null
    }

const surveyPhases = [
  'no_batch',
  'collecting',
  'ready_to_verify',
  'verified',
  'published',
  'installed',
] as const
const surveyRoles = {
  mark_track_reference: 'a',
  start_track_survey: 'b',
  take_track_sample: 'b',
  verify_track_samples: 'b',
  scan_track: 'b',
  install_rail: 'a',
} as const
export type SurveyCommand = keyof typeof surveyRoles
const bridges = ['bridge_1', 'bridge_2', 'bridge_3'] as const
type Bridge = (typeof bridges)[number]
interface SurveyOption {
  key: string
  label: string
}
interface SurveySample {
  id: string
  aim: string
  segments: Bridge[]
}
interface SurveyProgress {
  phase: (typeof surveyPhases)[number]
  ready: boolean
  commands: SurveyCommand[]
  reference_set: boolean
  near_done: boolean
  far_done: boolean
  segment: Bridge | null
}
export type StarlineSurvey = SurveyProgress &
  (
    | {
        role: 'a'
        maintenance_map: string | null
        markers: (SurveyOption & { detail: string })[]
        selected_marker: string | null
      }
    | {
        role: 'b'
        batch_id: string | null
        reference_id: string | null
        near: SurveySample | null
        far: SurveySample | null
        verification_id: string | null
        near_options: SurveyOption[]
        far_options: SurveyOption[]
      }
  )

export interface LighthouseSignal {
  phase: (typeof signalPhases)[number]
  contrast_confirmed: boolean
  contrast_marked: boolean
  commands: SignalCommand[]
  challenge_id: string | null
  beats: [Beat, Beat] | null
  own_reply?: [Beat, Beat]
  private_hint?: string
}
export interface GameSnapshot extends SaveEntry {
  // Ephemeral, validated command-response metadata; GET parsing never restores it.
  audio_events?: OperationAudioEvent[]
  // Set by the store after accepting a socket snapshot, never read from the wire.
  from_realtime?: true
  // Set by the store for the first acceptance of a consecutive command version.
  from_command?: true
  // A recovered state restores the scene without replaying transitions.
  restored?: true
  public: {
    clues: { id: string; text: string }[]
    ending: string | null
    events: { version: number; ordinal: number; kind: string; text: string }[]
    recap: {
      milestones: {
        version: number
        ordinal: number
        kind: string
        subject_id: string
        text: string
      }[]
      ending_id: string | null
      summary: string | null
    }
  }
  personal: {
    clues: { id: string; text: string }[]
    dialogue: DialogueTurn[]
    npc?: NpcView
    devices: Record<string, Record<string, Scalar>>
    observations: { topic: string; text: string }[]
    lighthouse_signal?: LighthouseSignal
    lighthouse_tide?: LighthouseTide
    starline_echo?: StarlineEcho
    starline_survey?: StarlineSurvey
  }
  available_actions: Action[]
  presentation: {
    operation_sfx?: string[]
    background: ImageRef | null
    cues: { id: string; alt_text: string; assets: ImageRef[] }[]
    visual_state?: { id: string; value: Scalar }[]
  }
}
export function object(v: unknown) {
  return isRecord(v) ? v : invalidResponse()
}
export function text(v: unknown): string {
  return typeof v === 'string' && v.trim() && v.length <= 2000 ? v : invalidResponse()
}
function integer(v: unknown, min = 0): number {
  return typeof v === 'number' && Number.isSafeInteger(v) && v >= min ? v : invalidResponse()
}
export function scalar(v: unknown): Scalar {
  return typeof v === 'string' ||
    typeof v === 'boolean' ||
    (typeof v === 'number' && Number.isSafeInteger(v))
    ? v
    : invalidResponse()
}
const nullableId = (v: unknown) => (v === null ? null : identifier(v))
const nullableText = (v: unknown) => (v === null ? null : text(v))
const clues = (v: unknown) =>
  list(v, (x) => {
    const r = object(x)
    return { id: identifier(r.id), text: text(r.text) }
  })
function media(v: unknown): ImageRef {
  const r = object(v)
  if (!['image', 'ambience', 'sfx', 'narration'].includes(String(r.kind))) return invalidResponse()
  return {
    asset_id: identifier(r.asset_id),
    kind: r.kind as ImageRef['kind'],
    alt_text: text(r.alt_text),
    transcript: nullableText(r.transcript),
  }
}
export function validParameter(p: Parameter, v: unknown): v is ParameterValue {
  if (v === null) return p.nullable === true
  return (
    (p.value_type === 'boolean'
      ? typeof v === 'boolean'
      : p.value_type === 'integer'
        ? typeof v === 'number' && Number.isSafeInteger(v)
        : typeof v === 'string' && (!p.max_length || Array.from(v).length <= p.max_length)) &&
    (!p.choices.length || p.choices.includes(v as Scalar))
  )
}
function parseSignal(value: unknown, role: SaveEntry['role']): LighthouseSignal {
  const data = object(value)
  const phase = signalPhases.find((item) => item === data.phase)
  const commands = list(
    data.commands,
    (value) => signalCommands.find((item) => item === value) ?? invalidResponse(),
  )
  const challenge = data.challenge_id
  function beats(value: unknown): [Beat, Beat] {
    if (
      !Array.isArray(value) ||
      value.length !== 2 ||
      !value.every((beat) => beat === 'short' || beat === 'long')
    )
      return invalidResponse()
    return [value[0], value[1]]
  }
  if (
    !phase ||
    typeof data.contrast_confirmed !== 'boolean' ||
    typeof data.contrast_marked !== 'boolean' ||
    (challenge !== null &&
      (typeof challenge !== 'string' ||
        !/^[0-9a-f]{8}-[0-9a-f]{4}-5[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(
          challenge,
        ))) ||
    (challenge === null) !== (data.beats === null) ||
    (role === 'b' && (data.own_reply !== undefined || data.private_hint !== undefined))
  )
    return invalidResponse()
  return {
    phase,
    commands,
    challenge_id: challenge,
    beats: data.beats === null ? null : beats(data.beats),
    contrast_confirmed: data.contrast_confirmed,
    contrast_marked: data.contrast_marked,
    ...(data.own_reply !== undefined ? { own_reply: beats(data.own_reply) } : {}),
    ...(data.private_hint !== undefined ? { private_hint: text(data.private_hint) } : {}),
  }
}
function parseTide(value: unknown, role: SaveEntry['role']): LighthouseTide {
  const data = object(value)
  const phase = tidePhases.find((item) => item === data.phase)
  const commands = list(data.commands, (value) => {
    const command = (Object.keys(tideRoles) as TideCommand[]).find((item) => item === value)
    return command && tideRoles[command] === role ? command : invalidResponse()
  })
  function reference(value: unknown): string | null {
    if (value === null) return null
    if (
      typeof value === 'string' &&
      /^[0-9a-f]{8}-[0-9a-f]{4}-5[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(value)
    )
      return value
    return invalidResponse()
  }
  if (
    !phase ||
    typeof data.powered !== 'boolean' ||
    typeof data.calibrated !== 'boolean' ||
    typeof data.stale !== 'boolean' ||
    (role === 'b' &&
      (data.records !== undefined ||
        data.reading !== undefined ||
        data.reading_id !== null ||
        data.submitted !== undefined)) ||
    (role === 'a' &&
      (data.scan !== undefined || data.scan_id !== null || data.verification_id !== null))
  )
    return invalidResponse()
  return {
    phase,
    commands,
    powered: data.powered,
    calibrated: data.calibrated,
    stale: data.stale,
    status: text(data.status),
    reading_id: reference(data.reading_id),
    range_id: reference(data.range_id),
    scan_id: reference(data.scan_id),
    verification_id: reference(data.verification_id),
    ...(data.records !== undefined
      ? {
          records: list(data.records, (value) => {
            const record = object(value)
            return { key: identifier(record.key), label: text(record.label) }
          }),
        }
      : {}),
    ...(data.reading !== undefined ? { reading: text(data.reading) } : {}),
    ...(data.submitted !== undefined ? { submitted: text(data.submitted) } : {}),
    ...(data.scan !== undefined ? { scan: text(data.scan) } : {}),
  }
}

function parseStarlineEcho(value: unknown, role: SaveEntry['role']): StarlineEcho {
  const echo = object(value)
  if (echo.role !== role || typeof echo.verified !== 'boolean') return invalidResponse()
  if (role === 'a') {
    if ('samples' in echo || 'shape' in echo || 'readout' in echo) return invalidResponse()
    return {
      role,
      verified: echo.verified,
      commands: list(echo.commands, (cmd) => (cmd === 'set_echo_baffle' ? cmd : invalidResponse())),
      position: identifier(echo.position),
      options: list(echo.options, (item) => {
        const option = object(item)
        return { position: identifier(option.position), label: text(option.label) }
      }),
      maintenance_hint: nullableText(echo.maintenance_hint),
    }
  }
  if ('position' in echo || 'options' in echo || 'maintenance_hint' in echo)
    return invalidResponse()
  const shape = echoShapes.find((candidate) => candidate === echo.shape)
  const samples =
    echo.samples === null
      ? null
      : list(echo.samples, (item) => {
          const sample = integer(item)
          return sample <= 100 ? sample : invalidResponse()
        })
  if (!shape || (samples ? samples.length !== 9 : shape !== 'unreadable')) return invalidResponse()
  return {
    role,
    verified: echo.verified,
    commands: list(echo.commands, (cmd) =>
      cmd === 'capture_echo_profile' ? cmd : invalidResponse(),
    ),
    shape,
    samples,
    readout: text(echo.readout),
  }
}

function parseStarlineSurvey(value: unknown, role: SaveEntry['role']): StarlineSurvey {
  const data = object(value)
  const phase = surveyPhases.find((candidate) => candidate === data.phase)
  const commands = list(data.commands, (value) => {
    const command = (Object.keys(surveyRoles) as SurveyCommand[]).find((key) => key === value)
    return command && surveyRoles[command] === role ? command : invalidResponse()
  })
  const bridge = (candidate: unknown): Bridge =>
    bridges.find((bridge) => bridge === candidate) ?? invalidResponse()
  const segment = data.segment === null ? null : bridge(data.segment)
  if (
    !phase ||
    data.role !== role ||
    typeof data.ready !== 'boolean' ||
    typeof data.reference_set !== 'boolean' ||
    typeof data.near_done !== 'boolean' ||
    typeof data.far_done !== 'boolean' ||
    Boolean(segment) !== (phase === 'published' || phase === 'installed')
  )
    return invalidResponse()
  const progress: SurveyProgress = {
    phase,
    commands,
    ready: data.ready,
    reference_set: data.reference_set,
    near_done: data.near_done,
    far_done: data.far_done,
    segment,
  }
  function option(item: unknown): SurveyOption {
    const result = object(item)
    return { key: identifier(result.key), label: text(result.label) }
  }
  if (role === 'a') {
    if (
      [
        'batch_id',
        'reference_id',
        'near',
        'far',
        'verification_id',
        'near_options',
        'far_options',
      ].some((key) => key in data)
    )
      return invalidResponse()
    return {
      ...progress,
      role,
      maintenance_map: nullableText(data.maintenance_map),
      markers: list(data.markers, (item) => ({
        ...option(item),
        detail: text(object(item).detail),
      })),
      selected_marker: data.selected_marker === null ? null : identifier(data.selected_marker),
    }
  }
  if (['maintenance_map', 'markers', 'selected_marker'].some((key) => key in data))
    return invalidResponse()
  function reference(value: unknown): string | null {
    if (value === null) return null
    return typeof value === 'string' &&
      /^[0-9a-f]{8}-[0-9a-f]{4}-5[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(value)
      ? value
      : invalidResponse()
  }
  function sample(value: unknown): SurveySample | null {
    if (value === null) return null
    const sample = object(value)
    const id = reference(sample.id)
    const segments = list(sample.segments, bridge)
    if (!id || !segments.length || new Set(segments).size !== segments.length)
      return invalidResponse()
    return { id, aim: identifier(sample.aim), segments }
  }
  return {
    ...progress,
    role,
    batch_id: reference(data.batch_id),
    reference_id: reference(data.reference_id),
    near: sample(data.near),
    far: sample(data.far),
    verification_id: reference(data.verification_id),
    near_options: list(data.near_options, option),
    far_options: list(data.far_options, option),
  }
}

export function parseGame(v: unknown): GameSnapshot {
  const r = object(v),
    entry = parseEntry(r),
    pub = object(r.public),
    personal = object(r.personal),
    recap = object(pub.recap),
    presentation = object(r.presentation)
  const devices: Record<string, Record<string, Scalar>> = Object.create(null)
  for (const [id, fields] of Object.entries(object(personal.devices))) {
    devices[identifier(id)] = Object.create(null)
    for (const [key, value] of Object.entries(object(fields)))
      devices[id]![identifier(key)] = scalar(value)
  }
  const dialogue = list(personal.dialogue, (value): DialogueTurn => {
    const turn = object(value)
    if (turn.mode !== 'demo' && turn.mode !== 'provider' && turn.mode !== 'fallback')
      return invalidResponse()
    return {
      question: text(turn.question),
      answer: text(turn.answer),
      mode: turn.mode,
      created_at: date(turn.created_at),
    }
  })
  let npc: NpcView | undefined
  if (personal.npc_view !== undefined) {
    const data = object(personal.npc_view)
    if (typeof data.can_talk !== 'boolean') return invalidResponse()
    npc = {
      name: text(data.name),
      can_talk: data.can_talk,
      hints: list(data.hints, (entry) => {
        const hint = object(entry),
          level = integer(hint.level, 1)
        if (level > 3) return invalidResponse()
        return { level, text: text(hint.text) }
      }),
    }
  }
  const actions = list(r.available_actions, (x) => {
    const a = object(x)
    return {
      id: identifier(a.id),
      kind: identifier(a.kind),
      parameters: list(a.parameters, (x) => {
        const p = object(x)
        if (
          !['boolean', 'integer', 'string'].includes(String(p.value_type)) ||
          (p.nullable !== undefined && p.nullable !== true)
        )
          return invalidResponse()
        const parameter: Parameter = {
          id: identifier(p.id),
          value_type: p.value_type as Parameter['value_type'],
          choices: list(p.choices, scalar),
          max_length: p.max_length === null ? null : integer(p.max_length, 1),
          ...(p.nullable ? { nullable: true as const } : {}),
        }
        if (parameter.choices.some((c) => !validParameter(parameter, c))) return invalidResponse()
        return parameter
      }),
    }
  })
  if (
    new Set(actions.map((a) => a.id)).size !== actions.length ||
    actions.some((a) => new Set(a.parameters.map((p) => p.id)).size !== a.parameters.length)
  )
    return invalidResponse()
  const operationSfx = list(presentation.operation_sfx ?? [], identifier)
  const authorizedSfx = new Set(
    list(presentation.cues, (x) => object(x)).flatMap((c) =>
      list(c.assets, media)
        .filter((a) => a.kind === 'sfx')
        .map((a) => a.asset_id),
    ),
  )
  if (
    new Set(operationSfx).size !== operationSfx.length ||
    operationSfx.some((id) => !authorizedSfx.has(id))
  )
    return invalidResponse()
  return {
    ...entry,
    public: {
      clues: clues(pub.clues),
      ending: nullableId(pub.ending),
      events: list(pub.events, (x) => {
        const e = object(x)
        return {
          version: integer(e.version, 1),
          ordinal: integer(e.ordinal, 1),
          kind: [
            'clue_shared',
            'scene_changed',
            'fact_changed',
            'vote_changed',
            'observation',
            'game_completed',
          ].includes(String(e.kind))
            ? identifier(e.kind)
            : invalidResponse(),
          text: text(e.text),
        }
      }),
      recap: {
        milestones: list(recap.milestones ?? [], (x) => {
          const m = object(x)
          return {
            version: integer(m.version, 1),
            ordinal: integer(m.ordinal, 1),
            kind: [
              'clue_shared',
              'scene_entered',
              'signal_locked',
              'clock_calibrated',
              'clock_repaired',
              'route_confirmed',
              'echo_profile_verified',
              'track_scanned',
              'rail_installed',
              'signal_confirmed',
              'station_signal_crosschecked',
              'train_dispatched',
              'game_completed',
            ].includes(String(m.kind))
              ? identifier(m.kind)
              : invalidResponse(),
            subject_id: identifier(m.subject_id),
            text: text(m.text),
          }
        }),
        ending_id: nullableId(recap.ending_id ?? null),
        summary: nullableText(recap.summary ?? null),
      },
    },
    personal: {
      clues: clues(personal.clues),
      dialogue,
      ...(npc ? { npc } : {}),
      devices,
      ...(personal.lighthouse_signal !== undefined
        ? { lighthouse_signal: parseSignal(personal.lighthouse_signal, entry.role) }
        : {}),
      ...(personal.lighthouse_tide !== undefined
        ? { lighthouse_tide: parseTide(personal.lighthouse_tide, entry.role) }
        : {}),
      ...(personal.starline_echo !== undefined
        ? { starline_echo: parseStarlineEcho(personal.starline_echo, entry.role) }
        : {}),
      ...(personal.starline_survey !== undefined
        ? { starline_survey: parseStarlineSurvey(personal.starline_survey, entry.role) }
        : {}),
      observations: list(personal.observations, (x) => {
        const o = object(x)
        return { topic: identifier(o.topic), text: text(o.text) }
      }),
    },
    available_actions: actions,
    presentation: {
      operation_sfx: operationSfx,
      visual_state: list(presentation.visual_state ?? [], (x) => {
        const effect = object(x)
        return { id: identifier(effect.id), value: scalar(effect.value) }
      }),
      background: presentation.background === null ? null : media(presentation.background),
      cues: list(presentation.cues, (x) => {
        const c = object(x)
        return { id: identifier(c.id), alt_text: text(c.alt_text), assets: list(c.assets, media) }
      }),
    },
  }
}
