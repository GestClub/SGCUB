import { useCallback, useEffect, useState } from 'react'
import { getCuotaPauses } from '../api/cuotas'

function useCuotaPauses() {
  const [state, setState] = useState({ pauses: [], firstPeriod: '', error: null })
  const [version, setVersion] = useState(0)

  useEffect(() => {
    let active = true
    getCuotaPauses()
      .then((data) => active && setState({ pauses: data.pausas, firstPeriod: data.primer_periodo, error: null }))
      .catch((error) => active && setState((current) => ({ ...current, error })))
    return () => { active = false }
  }, [version])

  const reload = useCallback(() => setVersion((current) => current + 1), [])

  return { ...state, reload }
}

export default useCuotaPauses
