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

export function chooseQuality(width: number, cpu: number, requested?: string): Quality {
  if (requested && Object.hasOwn(qualityProfiles, requested)) return requested as Quality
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

export function watchFrameBudget(initial: Quality) {
  let tier: RenderTier = initial
  let slowWindows = 0
  let start: number | undefined
  let last: number | undefined
  let times: number[] = []
  function reset() {
    start = last = undefined
    times = []
    slowWindows = 0
  }
  return {
    reset,
    get tier() {
      return tier
    },
    sample(time: number): RenderTier {
      if (tier === 'static') return tier
      start ??= time
      if (last !== undefined) times.push(time - last)
      last = time
      if (time - start < 5000) return tier
      times.sort((a, b) => a - b)
      const p95 = times[Math.ceil(times.length * 0.95) - 1] ?? 0
      slowWindows = p95 > qualityProfiles[tier].frameMs * 1.35 ? slowWindows + 1 : 0
      times = []
      start = time
      if (slowWindows === 2) {
        tier = nextTier[tier]
        reset()
      }
      return tier
    },
  }
}
