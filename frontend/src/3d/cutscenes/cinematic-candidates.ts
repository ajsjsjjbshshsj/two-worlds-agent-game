import type { cinematicShot } from './cinematic-events'

interface Captions {
  title: string
  text: string
  altText: string
  duration: number
  captions: { start: number; end: number; text: string }[]
}

const directory = '../assets/cinematics/'
const files = import.meta.glob<string>('../assets/cinematics/*.{png,mp4,webm}', {
  eager: true,
  query: '?url&no-inline',
  import: 'default',
})
const captions = import.meta.glob<Captions>('../assets/cinematics/*.json', {
  eager: true,
  import: 'default',
})

export function cinematicCandidate(shot: ReturnType<typeof cinematicShot>) {
  if (!shot) return null
  const prefix = directory + shot
  const video = files[prefix + '.mp4']
  const compatVideo = files[prefix + '.webm']
  const still = files[prefix + '.png']
  const words = captions[prefix + '.json']
  return video && compatVideo && still && words ? { ...words, video, compatVideo, still } : null
}
