import { lazy, Suspense, useCallback, useMemo, useState } from 'react'
import { RevertPaymentContext } from './revertPaymentContext'

const RevertPaymentFlow = lazy(() => import('./RevertPaymentFlow'))
const RevertSettlementFlow = lazy(() => import('./RevertSettlementFlow'))

// Mounted once in the main layout so the reversal survives the screen or modal that started it
function RevertPaymentProvider({ children }) {
  const [request, setRequest] = useState({ id: 0, opened: false, comprobanteId: null, settlement: null, onChanged: null })

  const openReversal = useCallback(({ comprobanteId = null, settlement = null, onChanged = null }) => {
    setRequest((current) => ({ id: current.id + 1, opened: true, comprobanteId, settlement, onChanged }))
  }, [])

  // Keep the request data while closing so the modal doesn't flash empty during its exit animation
  const close = useCallback(() => setRequest((current) => ({ ...current, opened: false })), [])

  const value = useMemo(() => ({ openReversal }), [openReversal])

  return (
    <RevertPaymentContext.Provider value={value}>
      {children}
      <Suspense fallback={null}>
        {request.comprobanteId && (
          <RevertPaymentFlow
            key={request.id}
            comprobanteId={request.comprobanteId}
            opened={request.opened}
            onClose={close}
            onChanged={request.onChanged ?? undefined}
          />
        )}
        {request.settlement && (
          <RevertSettlementFlow
            key={request.id}
            cuota={request.settlement.cuota}
            item={request.settlement.item}
            opened={request.opened}
            onClose={close}
            onChanged={request.onChanged ?? undefined}
          />
        )}
      </Suspense>
    </RevertPaymentContext.Provider>
  )
}

export default RevertPaymentProvider
