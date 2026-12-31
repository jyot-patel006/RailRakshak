import { Camera, Check, FileDown } from 'lucide-react'
import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { Button, ErrorNote, Field, Input, Loading, PageHeader, Panel, Select, SeverityBadge, SimTag, useFetch } from '../components/ui'
import { api, download } from '../lib/api'
import { useAuth } from '../lib/auth'
import { coord, dt, humanize, inr } from '../lib/format'
import { useLiveRefresh } from '../lib/live'

const FLOW = ['DETECTED', 'ALERTED', 'ASSIGNED', 'ACKNOWLEDGED', 'INVESTIGATING', 'EVIDENCE_COLLECTED', 'RESOLVED', 'REPORTED']
const LABEL: Record<string, string> = {
  DETECTED: 'Incident detected', ALERTED: 'Alert generated', ASSIGNED: 'Officer assigned', ACKNOWLEDGED: 'Alert acknowledged',
  INVESTIGATING: 'Investigation started', EVIDENCE_COLLECTED: 'Evidence collected', RESOLVED: 'Incident resolved', REPORTED: 'Report generated',
}

export default function IncidentDetail() {
  const { id } = useParams()
  const { can } = useAuth()
  const inc = useFetch<any>(`/api/incidents/${id}`, [id])
  useLiveRefresh(['incident'], inc.reload)
  const [note, setNote] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [res, setRes] = useState({ outcome: 'ATTEMPT_PREVENTED', note: '', loss: '', protected: '' })
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const i = inc.data
  if (!i) return <Loading />
  const idx = FLOW.indexOf(i.status)
  const go = async (fn: () => Promise<unknown>) => {
    setErr(null)
    setBusy(true)
    try { await fn(); inc.reload() } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  const transition = (status: string, extra: object = {}) => go(() => api(`/api/incidents/${i.id}/transition`, { body: { status, note, ...extra } }))
  const manage = can('incidents.manage')
  return (
    <div className="space-y-5">
      <PageHeader title={i.code} sub={<span className="flex flex-wrap items-center gap-2"><SeverityBadge s={i.severity} /> {i.title} {i.simulated ? <SimTag /> : null}</span>}
        actions={<Button variant="outline" onClick={() => go(() => download(`/api/incidents/${i.id}/report.pdf`, `${i.code}.pdf`))}><FileDown size={16} /> Download report (PDF)</Button>} />
      <Panel title="Workflow">
        <ol className="grid gap-2 sm:grid-cols-4 lg:grid-cols-8">
          {FLOW.map((s, n) => (
            <li key={s} className={`rounded-lg border px-2.5 py-2 text-[13px] ${n <= idx ? 'border-teal bg-teal/10' : 'line ink-3'}`} aria-current={n === idx ? 'step' : undefined}>
              <span className="flex items-center gap-1 font-semibold">{n <= idx ? <Check size={14} className="text-teal" /> : <span className="text-xs">{n + 1}</span>} {LABEL[s]}</span>
            </li>
          ))}
        </ol>
      </Panel>
      <ErrorNote error={err} />
      <div className="grid gap-5 lg:grid-cols-[1fr_420px]">
        <Panel title="Investigation record">
          <dl className="mb-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
            <div><dt className="ink-3 text-xs">Train / wagon</dt><dd>{i.train_number ?? '—'} / {i.wagon_number ?? '—'}</dd></div>
            <div><dt className="ink-3 text-xs">Nearest station</dt><dd>{i.station?.name ?? '—'}</dd></div>
            <div><dt className="ink-3 text-xs">Location</dt><dd>{coord(i.alert?.lat, i.alert?.lon)}</dd></div>
            <div><dt className="ink-3 text-xs">Assigned officer</dt><dd>{i.assigned_officer?.name ?? 'Unassigned'}</dd></div>
            <div><dt className="ink-3 text-xs">Opened</dt><dd>{dt(i.created_at)}</dd></div>
            <div><dt className="ink-3 text-xs">Outcome</dt><dd>{humanize(i.outcome)}</dd></div>
            {i.loss_inr ? <div><dt className="ink-3 text-xs">Loss (officer entered)</dt><dd>{inr(i.loss_inr)}</dd></div> : null}
            {i.protected_value_inr ? <div><dt className="ink-3 text-xs">Cargo verified intact (officer entered)</dt><dd>{inr(i.protected_value_inr)}</dd></div> : null}
          </dl>
          <ol className="relative ml-2 border-l-2 line">
            {i.records.map((r: any) => (
              <li key={r.id} className="mb-3 pl-4">
                <span aria-hidden className="absolute -left-[7px] mt-1.5 h-3 w-3 rounded-full bg-electric" />
                <div className="text-sm font-semibold">{humanize(r.action)} <span className="ink-3 font-normal">by {r.user} · {dt(r.created_at)}</span></div>
                {r.note ? <div className="ink-2 text-sm">{r.note}</div> : null}
                {r.evidence ? <button className="text-sm text-electric hover:underline" onClick={() => download(r.evidence, 'evidence')}>Download evidence</button> : null}
                {r.evidence_sha256 ? <div className="ink-3 text-xs">SHA-256 {r.evidence_sha256.slice(0, 24)}…</div> : null}
              </li>
            ))}
          </ol>
        </Panel>
        {manage ? (
          <div className="space-y-5">
            <Panel title="Next step">
              <div className="space-y-3">
                <Field label="Note for the record"><Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="RPF team reached wagon at 14:05" /></Field>
                <div className="flex flex-wrap gap-2">
                  {idx < FLOW.indexOf('ACKNOWLEDGED') ? <Button busy={busy} onClick={() => transition('ACKNOWLEDGED')}>Acknowledge</Button> : null}
                  {idx < FLOW.indexOf('INVESTIGATING') ? <Button busy={busy} variant={idx < 3 ? 'outline' : 'primary'} onClick={() => transition('INVESTIGATING')}>Start investigation</Button> : null}
                  <Button busy={busy} variant="outline" disabled={!note} onClick={() => go(async () => { await api(`/api/incidents/${i.id}/notes`, { body: { note } }); setNote('') })}>Add note</Button>
                </div>
              </div>
            </Panel>
            {idx < FLOW.indexOf('RESOLVED') ? (
              <Panel title="Evidence">
                <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (!file) return
                  const fd = new FormData(); fd.append('file', file); fd.append('note', note)
                  go(async () => { await api(`/api/incidents/${i.id}/evidence`, { form: fd }); setFile(null) }) }}>
                  <Field label="Photo, video or PDF (15 MB max)" hint="A SHA-256 fingerprint is recorded so the file can be shown to be unaltered">
                    <input type="file" accept="image/*,video/mp4,application/pdf" capture="environment" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
                  </Field>
                  <Button busy={busy} disabled={!file} type="submit"><Camera size={16} /> Upload evidence</Button>
                </form>
              </Panel>
            ) : null}
            {idx < FLOW.indexOf('RESOLVED') ? (
              <Panel title="Resolve">
                <div className="space-y-3">
                  <Field label="Outcome">
                    <Select value={res.outcome} onChange={(e) => setRes({ ...res, outcome: e.target.value })}>
                      <option value="ATTEMPT_PREVENTED">Attempt prevented</option><option value="THEFT_CONFIRMED">Theft confirmed</option>
                      <option value="FALSE_ALARM">False alarm</option><option value="DEVICE_FAULT">Device fault</option><option value="AUTHORIZED">Authorized activity</option>
                    </Select>
                  </Field>
                  <Field label="Resolution summary"><Input value={res.note} onChange={(e) => setRes({ ...res, note: e.target.value })} /></Field>
                  <div className="grid grid-cols-2 gap-2">
                    <Field label="Loss, ₹ (if any)"><Input inputMode="numeric" value={res.loss} onChange={(e) => setRes({ ...res, loss: e.target.value })} /></Field>
                    <Field label="Cargo verified intact, ₹"><Input inputMode="numeric" value={res.protected} onChange={(e) => setRes({ ...res, protected: e.target.value })} /></Field>
                  </div>
                  <p className="ink-3 text-xs">These values are entered by the officer. RailRakshak never estimates losses or savings by itself.</p>
                  <Button busy={busy} onClick={() => go(() => api(`/api/incidents/${i.id}/transition`, { body: { status: 'RESOLVED', note: res.note, outcome: res.outcome,
                    loss_inr: res.loss ? Number(res.loss) : null, protected_value_inr: res.protected ? Number(res.protected) : null } }))}>Resolve incident</Button>
                </div>
              </Panel>
            ) : null}
          </div>
        ) : null}
      </div>
    </div>
  )
}
