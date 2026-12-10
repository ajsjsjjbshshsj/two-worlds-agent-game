export interface ScenePlate {
  src: string
  alt: string
  key: string
}

const scenes: Record<string, Record<string, readonly string[]>> = {
  starline: { '1.2.0': ['survey', 'boarding', 'decision', 'completed'] },
  lighthouse: { '1.2.0': ['calibration', 'repair', 'decision', 'completed'] },
}

export function sceneCandidatesEnabled() {
  return import.meta.env.VITE_SCENE_CANDIDATES === '1'
}

export function allowsScenePlate(scriptId: string, version: string, role: string, sceneId: string) {
  if (role !== 'a' && role !== 'b') return false
  return scenes[scriptId]?.[version]?.includes(sceneId) ?? false
}

export async function loadScenePlate(
  scriptId: string,
  version: string,
  role: string,
  sceneId: string,
): Promise<ScenePlate | null> {
  if (!sceneCandidatesEnabled() || !allowsScenePlate(scriptId, version, role, sceneId)) return null
  const files = await import('./scene-plate-files')
  return files.plate(scriptId, version, role, sceneId)
}
