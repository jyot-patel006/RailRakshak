import { Check, UserPlus } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Button, Empty, ErrorNote, Field, Input, Loading, Modal, PageHeader, Panel, Select, SeverityBadge, SimTag, Table, useFetch } from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { ago, coord, dt, humanize } from '../lib/format'
import { useLiveRefresh } from '../lib/live'

export default function Alerts() {
  const { can } = useAuth()
  const [status, setStatus] = useState('OPEN,ACKNOWLEDGED')
  const [severity, setSeverity] = useState('')
  const [q, setQ] = useState('')
  const [hist, setHist] = useState(false)
  const qs = new URLSearchParams({ status, severity, q, include_history: String(hist) })
  const alerts = useFetch<any[]>(`/api/alerts?${qs}`, [qs.toString()])
  const officers = useFetch<any[]>('/api/officers')
  const notes = useFetch<any[]>('/api/notifications?limit=30')
  useLiveRefresh(['alert', 'alert_update'], () => { alerts.reload(); notes.reload() }, 300)
  const [detail, setDetail] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const act = async (fn: () => Promise<unknown>) => {
    setErr(null)
    try { await fn(); alerts.reload() } catch (e: any) { setErr(e.message) }
  }
  const open = async (id: number) => setDetail(await api(`/api/alerts/${id}`))
  return (
    <div className="space-y-5">
      <PageHeader title="Alerts" sub="Acknowledge alerts, assign officers and follow escalation. Unacknowledged alerts escalate automatically." />
      <ErrorNote error={err} />
      <Panel>
        <div className="mb-3 grid gap-2 md:grid-cols-[1fr_200px_200px_auto]">
          <Input aria-label="Search alerts" placeholder="Search title, alert ID, train or wagon" value={q} onChange={(e) => setQ(e.target.value)} />
          <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="OPEN,ACKNOWLEDGED">Needs action</option><option value="OPEN">Open</option><option value="ACKNOWLEDGED">Acknowledged</option>
            <option value="RESOLVED,FALSE_ALARM">Closed</option><option value="">All</option>
          </Select>
          <Select aria-label="Severity" value={severity} onChange={(e) => setSeverity(e.target.value)}>
            <option value="">All severities</option><option value="CRITICAL">Critical</option><option value="HIGH">High</option><option value="MEDIUM">Medium</option><option value="LOW">Low</option>
          </Select>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={hist} onChange={(e) => setHist(e.target.checked)} /> Include synthetic history</label>
        </div>
        {!alerts.data ? <Loading /> : alerts.data.length === 0 ? <Empty>No alerts match. Run a tamper scenario in the IoT simulator to see one arrive.</Empty> : (
          <Table head={['Alert', 'Severity', 'Incident', 'Train / wagon / seal', 'Location', 'Officer', 'Raised', 'Status', '']}>
            {alerts.data.map((a) => (
              <tr key={a.id} className={a.status === 'OPEN' ? 'rr-arrive' : ''}>
                <td><button className="text-left font-semibold hover:underline" onClick={() => open(a.id)}>{a.title}</button>
                  <div className="ink-3 text-xs">{a.code} {a.occurrences > 1 ? `· repeated ${a.occurrences}×` : ''} {a.simulated ? <SimTag /> : null}</div></td>
                <td><SeverityBadge s={a.severity} />{a.escalation_level ? <div className="text-xs font-semibold text-danger">Escalated L{a.escalation_level}</div> : null}</td>
                <td>{a.incident ? <Link className="text-electric hover:underline" to={`/app/incidents/${a.incident.id}`}>{a.incident.code}</Link> : '—'}</td>
                <td className="text-[13px]">{a.train_number ?? '—'}<div className="ink-3">{a.wagon_number ?? ''} {a.seal_serial ? `· ${a.seal_serial}` : ''}</div></td>
                <td className="text-[13px]">{a.nearest_station?.name ?? '—'}<div className="ink-3">{humanize(a.location_source)}{a.accuracy_m ? ` ±${Math.round(a.accuracy_m)} m` : ''}</div></td>
                <td className="text-[13px]">{a.assigned_officer?.name ?? 'Unassigned'}</td>
                <td className="ink-3 text-[13px]" title={dt(a.created_at)}>{ago(a.created_at)}</td>
                <td>{humanize(a.status)}</td>
                <td className="whitespace-nowrap">
                  <span className="flex gap-1">
                    {a.status === 'OPEN' && can('alerts.ack') ? <Button size="sm" onClick={() => act(() => api(`/api/alerts/${a.id}/ack`, { method: 'POST' }))}><Check size={14} /> Acknowledge</Button> : null}
                    {can('alerts.assign') && a.status !== 'RESOLVED' ? <AssignBtn a={a} officers={officers.data ?? []} onDone={alerts.reload} /> : null}
                  </span>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
      <Panel title="Notification log (SMS and e-mail are simulated)" pad={false}>
        <Table head={['Time', 'Alert', 'Channel', 'Recipient', 'Delivery', 'Message']} dense>
          {notes.data?.map((n) => (
            <tr key={n.id}><td className="ink-3 whitespace-nowrap">{ago(n.created_at)}</td><td>{n.alert}</td><td>{humanize(n.channel)}</td>
              <td>{n.recipient}</td><td>{humanize(n.status)}</td><td className="ink-2 max-w-[60ch] truncate">{n.message}</td></tr>
          ))}
        </Table>
      </Panel>
      <Modal open={!!detail} onClose={() => setDetail(null)} title={detail?.code ?? ''} wide>
        {detail ? (
          <div className="space-y-3 text-sm">
            <div className="flex items-center gap-2"><SeverityBadge s={detail.severity} /><strong className="text-base">{detail.title}</strong></div>
            <dl className="grid grid-cols-2 gap-2">
              <div><dt className="ink-3 text-xs">Incident type</dt><dd>{humanize(detail.alert_type)}</dd></div>
              <div><dt className="ink-3 text-xs">Date and time</dt><dd>{dt(detail.created_at)}</dd></div>
              <div><dt className="ink-3 text-xs">Train / wagon / seal</dt><dd>{detail.train_number} / {detail.wagon_number ?? '—'} / {detail.seal_serial ?? '—'}</dd></div>
              <div><dt className="ink-3 text-xs">GPS coordinates</dt><dd>{coord(detail.lat, detail.lon)}</dd></div>
              <div><dt className="ink-3 text-xs">Location accuracy</dt><dd>{humanize(detail.location_source)}{detail.accuracy_m ? ` · ±${Math.round(detail.accuracy_m)} m` : ''}</dd></div>
              <div><dt className="ink-3 text-xs">Nearest known station</dt><dd>{detail.nearest_station?.name ?? '—'}{detail.station_distance_m != null ? ` · ${(detail.station_distance_m / 1000).toFixed(1)} km` : ''}</dd></div>
              <div><dt className="ink-3 text-xs">Assigned officer</dt><dd>{detail.assigned_officer?.name ?? 'Unassigned'}</dd></div>
              <div><dt className="ink-3 text-xs">Acknowledgement</dt><dd>{detail.acknowledged_at ? `Acknowledged ${dt(detail.acknowledged_at)}` : 'Not acknowledged'}</dd></div>
            </dl>
            <div className="surface-2 rounded-lg p-3"><div className="ink-3 text-xs">Recommended response</div>{detail.recommended_response}</div>
            <h3 className="text-base font-semibold">Notifications sent</h3>
            <ul className="space-y-1">{detail.notifications.map((n: any, i: number) => <li key={i}>{humanize(n.channel)} to {n.recipient}: <span className="ink-3">{humanize(n.status)}</span></li>)}</ul>
            {detail.status !== 'RESOLVED' && detail.status !== 'FALSE_ALARM' && can('alerts.ack') ? (
              <div className="flex gap-2">
                <Button variant="outline" onClick={() => act(async () => { await api(`/api/alerts/${detail.id}/resolve`, { body: { false_alarm: true } }); setDetail(null) })}>Mark as false alarm</Button>
                <Button onClick={() => act(async () => { await api(`/api/alerts/${detail.id}/resolve`, { body: { false_alarm: false } }); setDetail(null) })}>Resolve alert</Button>
              </div>
            ) : null}
          </div>
        ) : null}
      </Modal>
    </div>
  )
}

function AssignBtn({ a, officers, onDone }: { a: any; officers: any[]; onDone: () => void }) {
  const [open, setOpen] = useState(false)
  const [id, setId] = useState('')
  return (
    <>
      <Button size="sm" variant="outline" onClick={() => setOpen(true)}><UserPlus size={14} /> Assign</Button>
      <Modal open={open} onClose={() => setOpen(false)} title={`Assign ${a.code}`}>
        <form className="space-y-3" onSubmit={async (e) => { e.preventDefault(); await api(`/api/alerts/${a.id}/assign`, { body: { officer_id: Number(id) } }); setOpen(false); onDone() }}>
          <Field label="Officer">
            <Select required value={id} onChange={(e) => setId(e.target.value)}>
              <option value="" disabled>Choose an officer</option>
              {officers.map((o) => <option key={o.id} value={o.id}>{o.name} · {o.division}{o.on_duty ? '' : ' (off duty)'}</option>)}
            </Select>
          </Field>
          <Button type="submit">Assign officer</Button>
        </form>
      </Modal>
    </>
  )
}
