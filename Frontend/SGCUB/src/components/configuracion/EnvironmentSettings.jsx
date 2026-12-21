import { useCallback, useEffect, useRef, useState } from 'react'
import {
  finishEnvironmentLoad,
  getBackendStartedAt,
  getSystemLogs,
  saveEnvironmentVariable,
  verifyEnvironmentKey,
} from '../../api/configuracion'
import useToast from '../../hooks/useToast'
import { formatDateTime } from '../cuota/cuotaPeriod'
import { getErrorMessage } from '../personas/format'
import { SMALL_BUTTON_CLASSES, compactInputClass } from './settingsForm'
import { CompactField, Notice, SettingsSection } from './settingsParts'

const RESTART_POLL_MS = 2000
const RESTART_TIMEOUT_MS = 3 * 60 * 1000

const isAccessError = (requestError) => (
  requestError.response?.status === 429 || Boolean(requestError.response?.data?.clave)
)

const accessErrorMessage = (requestError) => (
  requestError.response?.data?.clave?.[0] ?? getErrorMessage(requestError, 'No se pudo verificar la clave.')
)

const wait = (milliseconds) => new Promise((resolve) => { setTimeout(resolve, milliseconds) })

function Spinner({ active, icon }) {
  return (
    <span className={`material-symbols-outlined text-[18px] ${active ? 'animate-spin' : ''}`} aria-hidden="true">
      {active ? 'progress_activity' : icon}
    </span>
  )
}

function KeyGate({ id, access }) {
  const [key, setKey] = useState('')

  const submit = (event) => {
    event.preventDefault()
    if (key) access.unlock(key)
  }

  return (
    <form className="flex flex-wrap items-end gap-3" onSubmit={submit}>
      <CompactField id={id} label="Clave" error={access.error} className="w-full max-w-xs">
        <input
          id={id}
          type="password"
          autoComplete="off"
          className={compactInputClass(Boolean(access.error))}
          value={key}
          disabled={access.checking}
          onChange={(event) => setKey(event.target.value)}
        />
      </CompactField>
      <button type="submit" className={SMALL_BUTTON_CLASSES.primary} disabled={!key || access.checking}>
        <Spinner active={access.checking} icon="lock_open" />
        Ingresar
      </button>
    </form>
  )
}

function AddKeysSection({ access }) {
  const { showToast } = useToast()
  const [name, setName] = useState('')
  const [value, setValue] = useState('')
  const [errors, setErrors] = useState({})
  const [saving, setSaving] = useState(false)
  const [restarting, setRestarting] = useState(false)
  const [restartError, setRestartError] = useState('')
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  const save = async (event) => {
    event.preventDefault()
    setSaving(true)
    setErrors({})
    try {
      await saveEnvironmentVariable({ clave: access.key, nombre: name.trim(), valor: value })
      showToast({ title: `${name.trim()} guardada` })
      setName('')
      setValue('')
    } catch (requestError) {
      if (isAccessError(requestError)) access.lock(accessErrorMessage(requestError))
      else {
        const data = requestError.response?.data ?? {}
        setErrors({
          nombre: data.nombre?.[0],
          valor: data.valor?.[0],
          detail: data.nombre || data.valor ? '' : getErrorMessage(requestError, 'No se pudo guardar.'),
        })
      }
    } finally {
      setSaving(false)
    }
  }

  const waitForRestart = async (previousStart) => {
    const deadline = Date.now() + RESTART_TIMEOUT_MS
    while (mounted.current && Date.now() < deadline) {
      await wait(RESTART_POLL_MS)
      try {
        if (await getBackendStartedAt() !== previousStart) return true
      } catch {
        continue
      }
    }
    return false
  }

  const finish = async () => {
    setRestarting(true)
    setRestartError('')
    try {
      const { started_at: previousStart } = await finishEnvironmentLoad(access.key)
      const restarted = await waitForRestart(previousStart)
      if (!mounted.current) return
      if (restarted) showToast({ title: 'Cambios aplicados' })
      else setRestartError('El sistema no volvió a responder. Revisá el registro de la actualización nocturna.')
    } catch (requestError) {
      if (isAccessError(requestError)) access.lock(accessErrorMessage(requestError))
      else setRestartError(getErrorMessage(requestError, 'No se pudieron aplicar los cambios.'))
    } finally {
      if (mounted.current) setRestarting(false)
    }
  }

  const busy = saving || restarting

  return (
    <SettingsSection
      icon="key"
      title="Agregar claves"
      extra={access.key && (
        <button type="button" className={SMALL_BUTTON_CLASSES.secondary} onClick={finish} disabled={busy}>
          <Spinner active={restarting} icon="restart_alt" />
          {restarting ? 'Aplicando cambios...' : 'Finalizar carga'}
        </button>
      )}
    >
      {!access.key ? <KeyGate id="environment_key" access={access} /> : (
        <form className="flex flex-col gap-4" onSubmit={save}>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <CompactField id="environment_name" label="Nombre" error={errors.nombre}>
              <input
                id="environment_name"
                className={compactInputClass(Boolean(errors.nombre), 'font-mono')}
                autoComplete="off"
                spellCheck={false}
                maxLength={100}
                value={name}
                disabled={busy}
                onChange={(event) => setName(event.target.value.toUpperCase())}
              />
            </CompactField>
            <CompactField id="environment_value" label="Valor" error={errors.valor}>
              <input
                id="environment_value"
                type="password"
                autoComplete="new-password"
                className={compactInputClass(Boolean(errors.valor), 'font-mono')}
                maxLength={4000}
                value={value}
                disabled={busy}
                onChange={(event) => setValue(event.target.value)}
              />
            </CompactField>
          </div>
          {errors.detail && <Notice tone="error">{errors.detail}</Notice>}
          {restartError && <Notice tone="error">{restartError}</Notice>}
          <div>
            <button type="submit" className={SMALL_BUTTON_CLASSES.primary} disabled={busy || !name.trim() || !value}>
              <Spinner active={saving} icon="save" />
              Guardar
            </button>
          </div>
        </form>
      )}
    </SettingsSection>
  )
}

function BuildDate({ log }) {
  if (!log.exists) return <p className="text-base text-on-surface-variant">No se encontró el frontend local.</p>
  return (
    <div className="flex flex-col gap-1">
      <p className="text-base text-on-surface">Actualizado el {formatDateTime(log.modified_at)}</p>
      <p className="break-all font-mono text-sm text-on-surface-variant">{log.path}</p>
    </div>
  )
}

function LogViewer({ log }) {
  if (log.date_only) return <BuildDate log={log} />
  if (!log.exists || log.lines.length === 0) {
    return <p className="text-base text-on-surface-variant">Todavía no hay registros.</p>
  }
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-on-surface-variant">
        <span className="break-all font-mono">{log.path}</span>
        {log.modified_at && ` · Modificado el ${formatDateTime(log.modified_at)}`}
      </p>
      <pre className="max-h-96 overflow-auto rounded-lg border border-outline-variant/50 bg-surface-container-low p-3 font-mono text-xs leading-relaxed text-on-surface whitespace-pre-wrap break-all">
        {log.lines.join('\n')}
      </pre>
    </div>
  )
}

function SystemLogsSection({ access }) {
  const [logs, setLogs] = useState(null)
  const [selected, setSelected] = useState('')
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState('')
  const { key, lock } = access

  const load = useCallback(async () => {
    setLoading(true)
    setLoadError('')
    try {
      const data = await getSystemLogs(key)
      setLogs(data)
      setSelected((current) => (data.some((log) => log.key === current) ? current : data[0]?.key ?? ''))
    } catch (requestError) {
      if (isAccessError(requestError)) lock(accessErrorMessage(requestError))
      else setLoadError(getErrorMessage(requestError, 'No se pudieron leer los registros.'))
    } finally {
      setLoading(false)
    }
  }, [key, lock])

  useEffect(() => {
    if (key) load()
    else setLogs(null)
  }, [key, load])

  const current = logs?.find((log) => log.key === selected)

  return (
    <SettingsSection
      icon="terminal"
      title="Registros del sistema"
      extra={key && (
        <button type="button" className={SMALL_BUTTON_CLASSES.secondary} onClick={load} disabled={loading}>
          <Spinner active={loading} icon="refresh" />
          Actualizar
        </button>
      )}
    >
      {!key ? <KeyGate id="logs_key" access={access} /> : (
        <div className="flex flex-col gap-4">
          {loadError && <Notice tone="error">{loadError}</Notice>}
          {logs && (
            <div className="flex flex-wrap gap-2" role="tablist">
              {logs.map((log) => (
                <button
                  key={log.key}
                  type="button"
                  role="tab"
                  aria-selected={log.key === selected}
                  className={log.key === selected ? SMALL_BUTTON_CLASSES.primary : SMALL_BUTTON_CLASSES.secondary}
                  onClick={() => setSelected(log.key)}
                >
                  {log.title}
                </button>
              ))}
            </div>
          )}
          {current && <LogViewer log={current} />}
        </div>
      )}
    </SettingsSection>
  )
}

function useEnvironmentAccess() {
  const [key, setKey] = useState('')
  const [checking, setChecking] = useState(false)
  const [error, setError] = useState('')

  const lock = useCallback((message = '') => {
    setKey('')
    setError(message)
  }, [])

  const unlock = useCallback(async (candidate) => {
    setChecking(true)
    setError('')
    try {
      await verifyEnvironmentKey(candidate)
      setKey(candidate)
    } catch (requestError) {
      setError(accessErrorMessage(requestError))
    } finally {
      setChecking(false)
    }
  }, [])

  return { key, checking, error, lock, unlock }
}

export default function EnvironmentSettings() {
  const access = useEnvironmentAccess()

  return (
    <>
      <AddKeysSection access={access} />
      <SystemLogsSection access={access} />
    </>
  )
}
