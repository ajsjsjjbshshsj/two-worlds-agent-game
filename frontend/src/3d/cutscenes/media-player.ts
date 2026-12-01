export function playMedia(
  element: HTMLMediaElement,
  source: string,
  signal: AbortSignal,
  ended: () => void,
  failed: () => void,
) {
  let active = true
  function release() {
    if (!active) return
    active = false
    signal.removeEventListener('abort', release)
    element.removeEventListener('ended', onEnded)
    element.removeEventListener('error', onError)
    element.pause()
    element.removeAttribute('src')
    element.load()
  }
  function onEnded() {
    if (!active) return
    release()
    ended()
  }
  function onError() {
    if (!active) return
    release()
    failed()
  }
  if (signal.aborted) return () => {}
  signal.addEventListener('abort', release, { once: true })
  element.addEventListener('ended', onEnded)
  element.addEventListener('error', onError)
  element.src = source
  try {
    void element.play().catch(onError)
  } catch {
    onError()
  }
  return release
}
