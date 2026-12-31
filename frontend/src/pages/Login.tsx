import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Logo, useTheme } from '../components/Layout'
import { Button, ErrorNote, Field, Input } from '../components/ui'
import { useAuth } from '../lib/auth'
import { useT } from '../lib/i18n'

const DEMO = [
  ['admin', 'System Administrator'],
  ['dso.delhi', 'Divisional Security Officer'],
  ['control.op', 'Control Room Operator'],
  ['rpf.sharma', 'RPF Officer'],
  ['sm.kota', 'Station Master'],
  ['guard.cont', 'Guard / Train Manager'],
  ['maint.eng', 'Maintenance Engineer'],
]

export default function Login() {
  useTheme()
  const { login } = useAuth()
  const { t } = useT()
  const nav = useNavigate()
  const [username, setU] = useState('')
  const [password, setP] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const next = new URLSearchParams(location.search).get('next')
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setErr(null)
    try {
      const u = await login(username, password)
      nav(next ?? (u.role === 'rpf' || u.role === 'guard' ? '/officer' : '/app'))
    } catch (e: any) {
      setErr(e.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="grid min-h-full place-items-center p-4">
      <div className="w-full max-w-[400px]">
        <div className="mb-6 flex justify-center"><Logo /></div>
        <form onSubmit={submit} className="surface space-y-4 rounded-2xl p-6">
          <h1 className="text-[28px] font-bold">Sign in to the security console</h1>
          <Field label="Username"><Input autoFocus autoComplete="username" value={username} onChange={(e) => setU(e.target.value)} required /></Field>
          <Field label="Password"><Input type="password" autoComplete="current-password" value={password} onChange={(e) => setP(e.target.value)} required /></Field>
          <ErrorNote error={err} />
          <Button className="w-full" busy={busy} type="submit">{t('Sign in')}</Button>
        </form>
        <details className="surface mt-4 rounded-xl p-4 text-sm">
          <summary className="cursor-pointer font-semibold">Demo accounts (synthetic data)</summary>
          <p className="ink-3 mt-2">All demo accounts use the password <code>Rail@2026</code>. Choose a role to fill in the form.</p>
          <ul className="mt-2 grid gap-1">
            {DEMO.map(([u, r]) => (
              <li key={u}>
                <button type="button" className="flex w-full justify-between rounded px-2 py-1 text-left hover:bg-[var(--surface-2)]"
                  onClick={() => { setU(u); setP('Rail@2026') }}>
                  <span className="font-medium">{u}</span><span className="ink-3">{r}</span>
                </button>
              </li>
            ))}
          </ul>
        </details>
      </div>
    </div>
  )
}
