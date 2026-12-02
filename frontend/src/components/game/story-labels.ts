const stories = {
  lighthouse: {
    title: '跨时灯塔',
    roles: { a: '旧时守灯人', b: '未来观星者' },
    scenes: {
      calibration: '看不见的光路',
      repair: '让两个年代重新走动',
      decision: '把灯留给哪一次潮汐',
      completed: '两端共同点亮的回声',
    },
  },
  starline: {
    title: '末班星轨',
    roles: { a: '站台记录员', b: '列车驾驶员' },
    scenes: {
      survey: '让回声抵达',
      boarding: '交换信号',
      decision: '最后的岔路',
      completed: '末班之后',
    },
  },
} satisfies Record<
  string,
  { title: string; roles: Record<'a' | 'b', string>; scenes: Record<string, string> }
>

function story(id: string) {
  if (Object.hasOwn(stories, id)) return stories[id as keyof typeof stories]
  return undefined
}

export const storyTitle = (id: string) => story(id)?.title ?? '双人故事'
export const roleName = (id: string, role: 'a' | 'b') => story(id)?.roles[role] ?? '旅人'
export function sceneLabel(id: string, scene: string) {
  const scenes: Record<string, string> | undefined = story(id)?.scenes
  return scenes && Object.hasOwn(scenes, scene) ? scenes[scene] : '当前场景'
}
