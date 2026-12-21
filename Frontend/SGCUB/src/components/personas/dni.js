export const formatDni = (dni) => {
  if (!dni) return '—'
  const numero = Number(dni)
  return Number.isNaN(numero) ? dni : numero.toLocaleString('es-AR')
}
