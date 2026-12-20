import { useCallback, useEffect, useRef, useState } from 'react'
import { getCuotaPauses } from '../api/cuotas'

const POLL_INTERVAL_MS = 3000

function useCuotaPauses(onSettled) {
  const [state, setState] = useState({ pauses: [], firstPeriod: '', inProgress: false, error: null })
  const [version, setVersion] = useState(0)
  const wasInProgressRef = useRef(false)
  const onSettledRef = useRef(onSettled)

  useEffect(() => {
    onSettledRef.current = onSettled
  }, [onSettled])

  useEffect(() => {
    let active = true
    let timerId = null

    const fetchPauses = () => {
      getCuotaPauses()
        .then((data) => {
          if (!active) return
          const pauses = data.pausas ?? []
          const inProgress = Boolean(data.en_proceso || pauses.some((pause) => pause.en_proceso))
          setState({ pauses, firstPeriod: data.primer_periodo, inProgress, error: null })
          if (wasInProgressRef.current && !inProgress) {
            onSettledRef.current?.()
          }
          wasInProgressRef.current = inProgress
          if (inProgress) {
            timerId = setTimeout(fetchPauses, POLL_INTERVAL_MS)
          }
        })
        .catch((error) => {
          if (!active) return
          setState((current) => ({ ...current, error }))
        })
    }

    fetchPauses()
    return () => {
      active = false
      if (timerId) clearTimeout(timerId)
    }
  }, [version])

  const reload = useCallback(() => setVersion((current) => current + 1), [])

  return { ...state, reload }
}

export default useCuotaPauses
