import { useEffect, useState } from 'react'
import { useTheme } from '../components/Layout'
import { Button, ErrorNote, Field, Input, Loading, PageHeader, Panel, Select, useFetch } from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useT } from '../lib/i18n'
import { useLive } from '../lib/live'

const FIELDS: [string, string, string][] = [
  ['offline_timeout_s', 'Mark a device offline after (seconds)', 'Demo default 90 s. A field pilot would use 900 to 1800 s, matched to the heartbeat interval.'],
  ['escalation_l1_s', 'Escalate to the Divisional Security Officer after (seconds)', 'Applies to unacknowledged medium, high and critical alerts.'],
  ['escalation_l2_s', 'Escalate to the administrator after (seconds)', ''],
  ['low_battery_pct', 'Low battery threshold (%)', ''],
  ['alert_dedupe_window_s', 'Merge repeat alerts from one seal within (seconds)', 'Prevents alert storms from a flapping sensor.'],
  ['stationary_speed_kmh', 'Treat the train as stationary below (km/h)', 'Vibration while moving above this speed is classified as normal transit.'],
  ['unscheduled_stop_s', 'Flag an unscheduled stop outside station limits after (seconds)', ''],
]
const TOGGLES: [string, string][] = [
  ['notify_sms', 'SMS to assigned officer'], ['notify_email', 'E-mail to assigned officer'], ['notify_guard', 'Guard / Train Manager unit'],
  ['notify_tablet', 'Divisional control room tablets (high and critical)'], ['tag_replay_check', 'Reject replayed NFC tag counters'],
]

export default function Settings() {
  const { can } = useAuth()
  const { lang, setLang } = useT()
  const { dark, setDark } = useTheme()
  const { sound, setSound } = useLive()
  const s = useFetch<Record<string, string>>('/api/settings')
  const [v, setV] = useState<Record<string, string>>({})
  const [msg, setMsg] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => { if (s.data) setV(s.data) }, [s.data])
  const admin = can('settings.manage')
  const save = async () => {
    setErr(null)
    try { setV(await api('/api/settings', { method: 'PUT', body: v })); setMsg('Settings saved') } catch (e: any) { setErr(e.message) }
  }
  return (
    <div className="space-y-5">
      <PageHeader title="Settings" sub={admin ? 'Detection thresholds and notification channels apply to the whole system.' : 'Only a system administrator can change system thresholds. Your display preferences are below.'} />
      <Panel title="Display">
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Language"><Select value={lang} onChange={(e) => setLang(e.target.value as 'en' | 'hi')}><option value="en">English</option><option value="hi">हिंदी</option></Select></Field>
          <Field label="Theme"><Select value={dark ? 'dark' : 'light'} onChange={(e) => setDark(e.target.value === 'dark')}><option value="dark">Dark (control room)</option><option value="light">Light</option></Select></Field>
          <Field label="Audible alarm for high and critical alerts"><Select value={sound ? 'on' : 'off'} onChange={(e) => setSound(e.target.value === 'on')}><option value="on">On</option><option value="off">Off</option></Select></Field>
        </div>
      </Panel>
      {!s.data ? <Loading /> : (
        <Panel title="Detection and escalation">
          <div className="grid gap-4 md:grid-cols-2">
            {FIELDS.map(([k, label, hint]) => (
              <Field key={k} label={label} hint={hint}><Input type="number" min={0} disabled={!admin} value={v[k] ?? ''} onChange={(e) => setV({ ...v, [k]: e.target.value })} /></Field>
            ))}
          </div>
          <fieldset className="mt-5">
            <legend className="mb-2 font-semibold">Notification channels</legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {TOGGLES.map(([k, label]) => (
                <label key={k} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" disabled={!admin} checked={v[k] === '1'} onChange={(e) => setV({ ...v, [k]: e.target.checked ? '1' : '0' })} /> {label}
                </label>
              ))}
            </div>
            <p className="ink-3 mt-2 text-xs">SMS and e-mail are simulated in this prototype: messages are recorded in the notification log but not sent. A live gateway needs an authorised SMS provider and DLT-registered templates.</p>
          </fieldset>
          <ErrorNote error={err} />
          {msg ? <p role="status" className="mt-2 text-sm text-ok">{msg}</p> : null}
          {admin ? <Button className="mt-4" onClick={save}>Save settings</Button> : null}
        </Panel>
      )}
    </div>
  )
}
