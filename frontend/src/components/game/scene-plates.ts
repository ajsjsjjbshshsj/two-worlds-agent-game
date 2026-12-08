import lighthouseA from '../../3d/assets/candidates/lighthouse-a-tower.png?url'
import lighthouseB from '../../3d/assets/candidates/lighthouse-b-observatory.png?url'
import starlineA from '../../3d/assets/candidates/starline-a-platform.png?url'
import starlineB from '../../3d/assets/candidates/starline-b-cab.png?url'

export interface ScenePlate {
  src: string
  alt: string
}

const plates: Record<string, Record<string, ScenePlate>> = {
  starline: {
    a: {
      src: starlineA,
      alt: '冷蓝灰废弃站台、暖色站灯、锈蚀铁轨和雨雾。画面不含轨道编号或私人记录。',
    },
    b: {
      src: starlineB,
      alt: '青灰驾驶室、声呐屏幕、三组指示灯和隧道前窗。画面不含功率读数或灯号含义。',
    },
  },
  lighthouse: {
    a: {
      src: lighthouseA,
      alt: '风雨中的海边灯塔、灯室和海面。画面不含角度、潮刻或回信。',
    },
    b: {
      src: lighthouseB,
      alt: '海岸观测站、滤光玻璃和远处细光束。画面不含落点名称或私人读数。',
    },
  },
}

export function scenePlate(scriptId: string, role: string) {
  return plates[scriptId]?.[role] ?? null
}
