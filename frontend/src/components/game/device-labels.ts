import { localizedLabel } from './game-labels'

const names: Record<string, string> = {
  emitter: '发射器',
  receiver: '观测接收器',
  filter: '滤镜',
  power_router: '供电路由器',
  clock_box: '时钟箱',
  echo_gate: '回声闸',
  echo_baffle: '吸声挡片',
  power_panel: '能源面板',
  engine: '列车引擎',
  sonar: '声呐',
  lamp: '信号灯',
  platform: '接车轨道',
}

export const deviceLabel = (id: string) => localizedLabel(names, id, '设备')
