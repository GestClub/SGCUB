import { useEffect, useState } from 'react'
import { getWhatsAppReceiptFile } from '../../api/whatsapp'
import { SkeletonBlock, SkeletonStatus } from '../shared/Skeleton'

export default function ReceiptFilePreview({ receipt }) {
  const [file, setFile] = useState({ url: '', error: '' })

  useEffect(() => {
    if (!receipt.tiene_archivo) return undefined
    let active = true
    let url = ''
    getWhatsAppReceiptFile(receipt.id)
      .then((blob) => {
        url = URL.createObjectURL(blob)
        if (active) setFile({ url, error: '' })
      })
      .catch(() => active && setFile({ url: '', error: 'No se pudo cargar el archivo del comprobante.' }))
    return () => {
      active = false
      if (url) URL.revokeObjectURL(url)
    }
  }, [receipt.id, receipt.tiene_archivo])

  if (!receipt.tiene_archivo) {
    return <p className="rounded-lg border border-outline-variant/30 p-4 text-sm text-on-surface-variant">El archivo ya no está guardado.</p>
  }
  if (file.error) return <p role="alert" className="text-sm text-error">{file.error}</p>
  if (!file.url) {
    return (
      <SkeletonStatus label="Cargando el comprobante...">
        <SkeletonBlock className="h-[65dvh] w-full" />
      </SkeletonStatus>
    )
  }

  const isPdf = receipt.tipo_mime === 'application/pdf'
  return (
    <div className="flex flex-col gap-2">
      {isPdf ? (
        <iframe title="Comprobante recibido" src={file.url} className="h-[65dvh] min-h-96 w-full rounded-lg border border-outline-variant/30" />
      ) : (
        <img src={file.url} alt="Comprobante recibido por WhatsApp" className="max-h-[65dvh] w-full rounded-lg border border-outline-variant/30 object-contain bg-surface-container-low" />
      )}
      <a href={file.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 self-start text-sm font-semibold text-primary hover:underline">
        <span className="material-symbols-outlined text-[18px]" aria-hidden="true">open_in_new</span>
        Abrir en otra pestaña
      </a>
    </div>
  )
}
