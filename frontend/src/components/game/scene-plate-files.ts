import type { ScenePlate } from './scene-plates'

const alts: Record<string, Record<string, string>> = {
  starline: {
    a: '冷蓝灰废弃站台、暖色站灯、锈蚀铁轨和雨雾。画面不含轨道编号或私人记录。',
    b: '青灰驾驶室、声呐屏幕、三组指示灯和隧道前窗。画面不含功率读数或灯号含义。',
  },
  lighthouse: {
    a: '风雨中的海边灯塔、灯室和海面。画面不含角度、潮刻或回信。',
    b: '海岸观测站、滤光玻璃和远处细光束。画面不含落点名称或私人读数。',
  },
}

async function source(scriptId: string, role: string) {
  if (scriptId === 'starline' && role === 'a')
    return (await import('../../3d/assets/candidates/starline-a-platform.png?url')).default
  if (scriptId === 'starline' && role === 'b')
    return (await import('../../3d/assets/candidates/starline-b-cab.png?url')).default
  if (scriptId === 'lighthouse' && role === 'a')
    return (await import('../../3d/assets/candidates/lighthouse-a-tower.png?url')).default
  if (scriptId === 'lighthouse' && role === 'b')
    return (await import('../../3d/assets/candidates/lighthouse-b-observatory.png?url')).default
  return null
}

export async function plate(
  scriptId: string,
  version: string,
  role: string,
  sceneId: string,
): Promise<ScenePlate | null> {
  const src = await source(scriptId, role)
  const alt = alts[scriptId]?.[role]
  if (!src || !alt) return null
  return { src, alt, key: `${scriptId}:${version}:${role}:${sceneId}` }
}
