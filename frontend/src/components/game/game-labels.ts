import type { ParameterValue } from '../../types/game'

const fields: Record<string, string> = {
  target: '目标',
  angle: '角度',
  pattern: '光型',
  filter: '滤镜',
  mode: '维修模式',
  position: '位置',
  choice: '结局',
  engine: '引擎',
  sonar: '声呐',
  lamp: '信号灯',
  segment: '轨段',
  track: '接车轨道',
  marker_key: '参照标记',
  replace_batch_id: '待替换的测量批次',
  survey_batch_id: '测量批次',
  sample_type: '采样距离',
  aim: '瞄准位置',
  reference_id: '参照记录',
  near_sample_id: '近端样本',
  far_sample_id: '远端样本',
  verification_id: '复核记录',
  clue_id: '线索',
  question: '问题',
  shade: '遮光位置',
  marks: '刻尺对照',
  clearance_id: '间隙检查',
  lock_id: '机械锁',
  permit_id: '接近许可',
}
const choices: Record<string, string> = {
  maintenance_log: '维护日志',
  sea_chart: '海图',
  clock_gears: '时钟齿轮',
  station_log: '站务记录',
  power_board: '功率板',
  observatory: '观测站',
  shore: '岸边',
  tower: '灯塔',
  pulse: '脉冲',
  steady: '稳定',
  amber: '琥珀色',
  clear: '透明',
  blue: '蓝色',
  guide_now: '立即引航',
  wait_tide: '等待潮汐',
  return_station: '直接归站',
  rescue_detour: '绕行救援',
  closed: '关闭',
  east: '东侧',
  west: '西侧',
  crosswise: '横向',
  stowed: '收起',
  damped: '吸声',
  bridge_2: '二号桥接段',
  track_1: '一号轨',
  track_2: '二号轨',
  track_3: '三号轨',
  unset: '尚未选择',
  crossbeam_pin: '横梁定位销',
  service_pin: '检修定位销',
  platform_glass: '站台玻璃',
  main_pin: '主定位销',
  near: '近端',
  far: '远端',
  near_glare: '近端眩光',
  near_anchor: '近端锚点',
  far_edge: '远侧边缘',
  bridge_anchor: '桥接锚点',
  glass_panel: '遮住站台玻璃',
  lamp_hood: '遮住车灯',
  single_mark: '一道刻痕',
  double_mark: '两道刻痕',
}
const actions: Record<string, string> = {
  inspect: '检查物件',
  set_emitter: '调节发射器',
  set_filter: '切换滤镜',
  lock_signal: '锁定信号',
  route_power: '调整供电',
  repair_clock: '维修时钟',
  confirm_route: '确认航道',
  set_echo_gate: '调整回声闸',
  allocate_power: '分配设备能源',
  scan_track: '扫描轨道',
  install_rail: '安装导轨',
  confirm_signal: '确认信号',
  set_platform: '选择接车轨道',
  verify_station_signal: '交叉核对信号',
  inspect_platform_clearance: '检查轨道间隙',
  lock_platform_alignment: '锁定接车轨道',
  confirm_approach_check: '确认接近许可',
  dispatch_train: '执行列车发车',
  vote_ending: '共同决定',
  share_clue: '分享已发现线索',
  mark_track_reference: '标记轨道参照',
  start_track_survey: '开启轨道勘测',
  take_track_sample: '采集轨道样本',
  verify_track_samples: '复核轨道样本',
  talk: '询问角色',
}

export function localizedLabel(names: Record<string, string>, id: string, fallback: string) {
  if (Object.hasOwn(names, id)) return names[id]!
  if (import.meta.env.DEV) console.warn('缺少游戏界面中文名称', id)
  return fallback
}

export const fieldLabel = (id: string) => localizedLabel(fields, id, '参数')
export const actionLabel = (id: string) => localizedLabel(actions, id, '执行行动')
export function parameterChoiceLabel(
  field: string,
  choice: ParameterValue,
  index: number,
  clues: readonly { id: string; text: string }[] = [],
) {
  if (field === 'clue_id') {
    const clue = clues.find(({ id }) => id === choice)
    if (clue) return clue.text
    if (import.meta.env.DEV) console.warn('分享选项缺少个人线索', choice)
    return `线索 ${index + 1}`
  }
  if (field === 'clearance_id') return '本人当前的间隙检查'
  if (field === 'lock_id') return '站台当前的机械锁'
  if (field === 'permit_id') return '本人当前的接近许可'
  return choiceLabel(field, choice, `选项 ${index + 1}`)
}

export function choiceLabel(field: string, choice: ParameterValue, fallback = '未知状态') {
  if (choice === null) return '未设置'
  if (typeof choice === 'boolean') return choice ? '开启' : '关闭'
  if (typeof choice === 'number') return field === 'angle' ? `${choice}°` : String(choice)
  if (field === 'mode' && choice === 'steady') return '稳定维修'
  return localizedLabel(choices, choice, fallback)
}
