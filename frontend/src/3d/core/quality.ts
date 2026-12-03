export const qualityProfiles = {
  'pc-high': { frameMs: 1000 / 60, dpr: 2, pixels: 580_000, detail: true, flicker: 0.065 },
  'pc-standard': { frameMs: 1000 / 60, dpr: 1.5, pixels: 330_000, detail: true, flicker: 0.04 },
  'mobile-standard': {
    frameMs: 1000 / 30,
    dpr: 1.25,
    pixels: 190_000,
    detail: true,
    flicker: 0.025,
  },
  'mobile-low': { frameMs: 1000 / 30, dpr: 1, pixels: 100_000, detail: false, flicker: 0 },
} as const
export type Quality = keyof typeof qualityProfiles
export type RenderTier = Quality | 'static'

const nextTier: Record<Quality, RenderTier> = {
  'pc-high': 'pc-standard',
  'pc-standard': 'mobile-low',
  'mobile-standard': 'mobile-low',
  'mobile-low': 'static',
}

export interface SceneConnection extends EventTarget {
  effectiveType?: string
  saveData?: boolean
}

export type SceneNavigator = Navigator & { connection?: SceneConnection; deviceMemory?: number }

export function allowStationDownload(
  connection?: Pick<SceneConnection, 'effectiveType' | 'saveData'>,
) {
  return !connection?.saveData && !['slow-2g', '2g'].includes(connection?.effectiveType ?? '')
}

export function chooseQuality(
  width: number,
  cpu: number,
  requested?: string,
  profile?: { memory?: number; effectiveType?: string },
): Quality {
  if (requested && Object.hasOwn(qualityProfiles, requested)) return requested as Quality
  if (profile?.effectiveType === '3g' || (profile?.memory !== undefined && profile.memory <= 2))
    return 'mobile-low'
  if (width < 550) return cpu >= 6 ? 'mobile-standard' : 'mobile-low'
  return cpu >= 8 ? 'pc-high' : 'pc-standard'
}

export function pixelRatio(
  profile: (typeof qualityProfiles)[Quality],
  width: number,
  height: number,
  dpr: number,
) {
  return Math.min(profile.dpr, dpr, Math.sqrt(profile.pixels / (width * height)))
}

export function frameScheduler() {
  // Common RAF timestamps are quantized. The tolerance applies to the deadline,
  // so early callbacks do not shift the schedule on later refreshes.
  const toleranceMs = 0.5
  let origin: number | undefined
  let lastTime = -Infinity
  let nextFrame = 0
  return {
    reset() {
      origin = undefined
      lastTime = -Infinity
      nextFrame = 0
    },
    due(time: number, frameMs: number) {
      if (origin === undefined || time < lastTime) {
        origin = time
        nextFrame = 0
      }
      lastTime = time
      const scheduled = Math.floor((time - origin + toleranceMs) / frameMs)
      if (scheduled < nextFrame) return false
      // Consume all expired deadlines, allowing at most one draw per RAF.
      nextFrame = scheduled + 1
      return true
    },
  }
}

export function watchFrameBudget(initial: Quality) {
  const previousTier = new Map<Quality, Quality>()
  for (let tier = initial; nextTier[tier] !== 'static'; ) {
    const lower = nextTier[tier] as Quality
    previousTier.set(lower, tier)
    tier = lower
  }
  // Retry each higher tier once per mount. A failed probe cannot loop indefinitely.
  const probed = new Set<Quality>()
  let tier: RenderTier = initial
  let slowWindows = 0
  let healthyWindows = 0
  let start: number | undefined, last: number | undefined, lastRefresh: number | undefined
  let drawIntervals: number[] = []
  let refreshIntervals: number[] = []
  let cpuTimes: number[] = []
  function percentile(samples: number[], fraction: number) {
    samples.sort((a, b) => a - b)
    return samples[Math.ceil(samples.length * fraction) - 1]
  }
  function clearWindow() {
    drawIntervals = []
    refreshIntervals = []
    cpuTimes = []
  }
  function reset() {
    start = last = lastRefresh = undefined
    slowWindows = healthyWindows = 0
    clearWindow()
  }
  return {
    reset,
    get tier() {
      return tier
    },
    observeRefresh(time: number) {
      if (lastRefresh !== undefined) {
        const gap = time - lastRefresh
        if (gap > 0 && gap < 1000) refreshIntervals.push(gap)
      }
      lastRefresh = time
    },
    sample(time: number, cpuMs?: number): RenderTier {
      if (tier === 'static') return tier
      // Suspended RAF streams can jump even without a visibility event.
      if (last !== undefined && (time < last || time - last >= 1000)) reset()
      if (start === undefined) start = time
      if (last !== undefined && time > last) drawIntervals.push(time - last)
      if (cpuMs !== undefined) cpuTimes.push(cpuMs)
      last = time
      const elapsed = time - start
      if (elapsed < 5000) return tier
      const { frameMs } = qualityProfiles[tier]
      const mean = elapsed / drawIntervals.length
      const refresh = percentile(refreshIntervals, 0.5)
      const p95 = percentile(drawIntervals, 0.95)
      // Normal draws can span adjacent multiples of the display cadence at 75/90/144 Hz.
      const expectedWorst = refresh && Math.ceil((frameMs - 0.5) / refresh) * refresh + 1
      const slow =
        mean > frameMs * 1.35 ||
        (expectedWorst !== undefined &&
          p95 !== undefined &&
          p95 > Math.max(frameMs * 1.35, expectedWorst))
      const higher = previousTier.get(tier)
      const cpuP95 = percentile(cpuTimes, 0.95)
      const healthy =
        !slow &&
        higher !== undefined &&
        !probed.has(higher) &&
        mean <= frameMs * 1.03 &&
        refresh !== undefined &&
        refresh <= qualityProfiles[higher].frameMs * 1.1 &&
        cpuP95 !== undefined &&
        cpuP95 < qualityProfiles[higher].frameMs * 0.6
      slowWindows = slow ? slowWindows + 1 : 0
      healthyWindows = healthy ? healthyWindows + 1 : 0
      start = time
      clearWindow()
      if (slowWindows === 2) {
        tier = nextTier[tier]
        reset()
      } else if (higher !== undefined && healthyWindows === 4) {
        tier = higher
        probed.add(higher)
        reset()
      }
      return tier
    },
  }
}
