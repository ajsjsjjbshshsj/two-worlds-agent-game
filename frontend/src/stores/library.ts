import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'
import { useIdentityStore } from './identity'
import { usePairsStore } from './pairs'
import { libraryApi } from '../services/library'
import { ApiError } from '../services/http'
import {
  invalidResponse,
  type ScriptMetadata,
  type SaveEntry,
  type SaveSummary,
} from '../types/resources'

export const useLibraryStore = defineStore('library', () => {
  const identity = useIdentityStore(),
    pairs = usePairsStore()
  const pairId = ref<string | null>(null),
    scripts = ref<ScriptMetadata[]>([]),
    saves = ref<SaveSummary[]>([]),
    entry = ref<SaveEntry | null>(null)
  const loading = ref(false),
    busy = ref(false),
    error = ref<{ code: string; message: string } | null>(null)
  let epoch = 0,
    reading = 0
  const progressReady = ref(false)
  let catalogRequest: ReturnType<typeof libraryApi.catalog> | undefined
  function publicCatalog() {
    catalogRequest ??= libraryApi.catalog().finally(() => (catalogRequest = undefined))
    return catalogRequest
  }
  function reset() {
    epoch++
    reading++
    pairId.value = null
    progressReady.value = false
    saves.value = []
    entry.value = null
    loading.value = false
    busy.value = false
    error.value = null
  }
  watch(() => identity.sessionGeneration, reset, { flush: 'sync' })
  function fail(cause: unknown) {
    const problem = cause instanceof ApiError ? cause : new ApiError(0, 'NETWORK_ERROR', true)
    if (problem.status === 401) identity.expireSession()
    error.value = { code: problem.code, message: problem.message }
  }
  async function load(id: string) {
    if (pairId.value !== id) reset()
    else if (busy.value) return
    else epoch++
    pairId.value = id
    error.value = null
    if (!identity.authenticated) return
    const current = epoch
    loading.value = true
    try {
      const [catalog, progress] = await Promise.all([publicCatalog(), libraryApi.saves(id)])
      if (current !== epoch) return
      if (
        progress.some((s) => s.pair_id !== id) ||
        new Set(progress.map((s) => s.id)).size !== progress.length ||
        new Set(catalog.map((s) => s.id + '@' + s.content_version)).size !== catalog.length
      )
        invalidResponse()
      scripts.value = catalog
      saves.value = [...progress].sort(
        (a, b) => Date.parse(b.created_at) - Date.parse(a.created_at),
      )
      progressReady.value = true
    } catch (cause) {
      if (current === epoch) fail(cause)
    } finally {
      if (current === epoch) loading.value = false
    }
  }
  async function open(scriptId: string, version?: string, archiveId?: string) {
    const id = pairId.value
    if (!identity.authenticated || !id || busy.value || !progressReady.value) return null
    const old = saves.value.find(
        (s) => s.script_id === scriptId && (!archiveId || s.id === archiveId),
      ),
      metadata = scripts.value.find(
        (s) => s.id === scriptId && (!version || s.content_version === version),
      )
    if (!old && pairs.pairs.find((p) => p.id === id)?.member_count !== 2) {
      fail(new ApiError(422, 'PAIR_NOT_READY', false))
      return null
    }
    if (!old && (!metadata || archiveId)) return null
    const current = epoch
    busy.value = true
    error.value = null
    entry.value = null
    try {
      const result = old
        ? await libraryApi.read(old.id)
        : await libraryApi.create(id, scriptId, metadata!.content_version)
      if (current !== epoch) return null
      if (
        result.pair_id !== id ||
        result.script_id !== scriptId ||
        (!old && result.script_version !== metadata!.content_version) ||
        (old &&
          (result.id !== old.id ||
            result.script_version !== old.script_version ||
            result.version < old.version))
      )
        invalidResponse()
      entry.value = result
      return result.id
    } catch (cause) {
      if (current === epoch) fail(cause)
      return null
    } finally {
      if (current === epoch) busy.value = false
    }
  }
  async function replay(saveId: string, version: string) {
    const previous = saves.value.find((save) => save.id === saveId && save.completed)
    if (!previous || !progressReady.value || !identity.authenticated || busy.value) return null
    if (
      version !== previous.script_version &&
      !scripts.value.some(
        (edition) => edition.id === previous.script_id && edition.content_version === version,
      )
    )
      return null
    const current = epoch
    busy.value = true
    error.value = null
    try {
      const result = await libraryApi.replay(saveId, version)
      if (current !== epoch) return null
      if (
        result.id === saveId ||
        result.pair_id !== previous.pair_id ||
        result.script_id !== previous.script_id ||
        result.script_version !== version
      )
        invalidResponse()
      entry.value = result
      return result.id
    } catch (cause) {
      if (current === epoch) fail(cause)
      return null
    } finally {
      if (current === epoch) busy.value = false
    }
  }
  async function read(id: string) {
    if (!identity.authenticated) return
    const current = ++reading,
      context = epoch
    entry.value = null
    loading.value = true
    error.value = null
    try {
      const result = await libraryApi.read(id)
      if (current === reading && context === epoch) {
        if (result.id !== id) invalidResponse()
        entry.value = result
      }
    } catch (cause) {
      if (current === reading && context === epoch) fail(cause)
    } finally {
      if (current === reading && context === epoch) loading.value = false
    }
  }
  return {
    pairId,
    scripts,
    saves,
    entry,
    loading,
    busy,
    error,
    load,
    open,
    read,
    progressReady,
    replay,
    cards: computed(() => {
      const grouped = new Map<string, ScriptMetadata[]>()
      for (const script of scripts.value) {
        const editions = grouped.get(script.id) ?? []
        editions.push(script)
        grouped.set(script.id, editions)
      }
      return [...grouped.values()].map((editions) => {
        editions.sort((a, b) => (newerVersion(a.content_version, b.content_version) ? -1 : 1))
        const available = saves.value.filter(
          (save) => save.pair_id === pairId.value && save.script_id === editions[0]!.id,
        )
        const save = available[0] ?? null
        const script =
          editions.find((edition) => edition.content_version === save?.script_version) ??
          editions[0]!
        return { script, save, editions, archives: available.slice(1) }
      })
    }),
    reset,
  }
})

function newerVersion(candidate: string, current: string): boolean {
  const left = candidate.split('.'),
    right = current.split('.')
  for (let index = 0; index < 3; index++) {
    const a = left[index]!,
      b = right[index]!
    if (a !== b) return a.length !== b.length ? a.length > b.length : a > b
  }
  return false
}
