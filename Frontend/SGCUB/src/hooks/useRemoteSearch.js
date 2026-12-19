import { useEffect, useState } from 'react'

export const SEARCH_DELAY_MS = 200

const EMPTY_RESULTS = []
const CACHE_LIMIT = 50
const EMPTY_STATE = { cache: new Map(), failed: null }

const withResults = (cache, term, results) => {
  const next = new Map(cache)
  next.delete(term)
  next.set(term, results)
  if (next.size > CACHE_LIMIT) next.delete(next.keys().next().value)
  return next
}

function useRemoteSearch(query, fetcher, { minLength = 2, delay = SEARCH_DELAY_MS, enabled = true } = {}) {
  const [state, setState] = useState(EMPTY_STATE)

  const term = String(query ?? '').trim()
  const isActive = enabled && term.length >= minLength
  const cached = isActive ? state.cache.get(term) : undefined
  const failed = isActive && cached === undefined && state.failed?.term === term ? state.failed.error : null
  const isCached = cached !== undefined

  useEffect(() => {
    if (!isActive || isCached) return undefined

    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const results = (await fetcher(term, { signal: controller.signal })) ?? EMPTY_RESULTS
        setState((current) => ({ cache: withResults(current.cache, term, results), failed: null }))
      } catch (requestError) {
        if (controller.signal.aborted) return
        console.error('Search request failed:', requestError)
        setState((current) => ({ ...current, failed: { term, error: requestError } }))
      }
    }, delay)

    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [term, isActive, isCached, fetcher, delay])

  return {
    term,
    isActive,
    isSearching: isActive && !isCached && !failed,
    results: cached ?? EMPTY_RESULTS,
    error: failed,
  }
}

export default useRemoteSearch
