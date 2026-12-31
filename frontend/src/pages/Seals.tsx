import { Plus } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Button, Empty, ErrorNote, Field, Input, Loading, Modal, PageHeader, Panel, Select, SimTag, StatusBadge, Table, useFetch } from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { ago, dt, humanize } from '../lib/format'
import { useLiveRefresh } from '../lib/live'

const SEAL_STATES = ['AVAILABLE', 'INSTALLED', 'ARMED', 'SUSPICIOUS', 'TAMPERED', 'AUTHORIZED_OPEN', 'MISSING', 'INSPECTION', 'INACTIVE', 'RETIRED']

export default function Seals() {
  const { can } = useAuth()
  const [sp] = useSearchParams()
  const [q, setQ] = useState(sp.get('q') ?? '')
  const [status, setStatus] = useState('')
  const seals = useFetch<any[]>(`/api/seals?${new URLSearchParams({ q, status })}`, [q, status])
  const auths = useFetch<any[]>('/api/authorizations')
  useLiveRefresh(['wagon', 'authorization', 'event'], () => { seals.reload(); auths.reload() }, 800)
  const [reg, setReg] = useState(false)
  const [act, setAct] = useState<{ kind: string; seal: any } | null>(null)
  const [msg, setMsg] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setErr(null)
    try {
      await fn()
      setMsg(ok)
      seals.reload()
      auths.reload()
    } catch (e: any) {
      setErr(e.message)
    }
  }
  return (
    <div className="space-y-5">
      <PageHeader title="Smart seals" sub="Register seals, bind them to wagons, approve authorized openings and return inspected seals to service."
        actions={can('seals.manage') ? <Button onClick={() => setReg(true)}><Plus size={16} /> Register seal</Button> : null} />
      {msg ? <div role="status" className="rounded-lg border border-ok/40 bg-ok/10 px-3 py-2 text-sm">{msg}</div> : null}
      <ErrorNote error={err} />
      <Panel title="Authorized opening requests" pad={false}>
        {!auths.data ? <Loading /> : auths.data.length === 0 ? <Empty>No requests yet. Station staff request an opening from a seal row below; an approver then signs it.</Empty> : (
          <Table head={['Code', 'Seal', 'Wagon', 'Station', 'Reason', 'Requested by', 'Status', 'Valid until', '']} dense>
            {auths.data.slice(0, 12).map((a) => (
              <tr key={a.id}>
                <td className="font-semibold">{a.code}</td><td>{a.seal_serial}</td><td>{a.wagon_number ?? '—'}</td><td>{a.station}</td>
                <td>{a.reason}</td><td>{a.requested_by}</td><td>{humanize(a.status)}{a.approved_by ? ` by ${a.approved_by}` : ''}</td>
                <td className="ink-3">{dt(a.valid_to)}</td>
                <td className="whitespace-nowrap">{a.status === 'PENDING' && can('authorizations.approve') ? (
                  <span className="flex gap-1">
                    <Button size="sm" onClick={() => run(() => api(`/api/authorizations/${a.id}/decide`, { body: { approve: true } }), `${a.code} approved and signed`)}>Approve</Button>
                    <Button size="sm" variant="outline" onClick={() => run(() => api(`/api/authorizations/${a.id}/decide`, { body: { approve: false } }), `${a.code} rejected`)}>Reject</Button>
                  </span>) : null}</td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
      <Panel title="Seal inventory">
        <div className="mb-3 grid gap-2 sm:grid-cols-[1fr_220px]">
          <Input placeholder="Search serial, tag UID, device or wagon" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search seals" />
          <Select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filter by lifecycle state">
            <option value="">All lifecycle states</option>
            {SEAL_STATES.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
          </Select>
        </div>
        {!seals.data ? <Loading /> : seals.data.length === 0 ? <Empty>No seals match. Register a seal to add it to the inventory.</Empty> : (
          <Table head={['Serial', 'Tag UID', 'Device', 'Lifecycle', 'Display', 'Wagon', 'Reuse', 'Last verified', 'Actions']} dense>
            {seals.data.map((s) => (
              <tr key={s.id}>
                <td className="font-semibold">{s.serial} {s.device?.simulated ? <SimTag /> : null}</td>
                <td className="ink-2">{s.seal_uid}</td>
                <td>{s.device?.device_uid ?? '—'}<div className="ink-3 text-xs">HW {s.device?.hw_version} · fw {s.device?.firmware_version}</div></td>
                <td>{humanize(s.status)}{s.tamper_latched ? <div className="text-xs font-semibold text-danger">Tamper latched</div> : null}</td>
                <td>{s.status === 'AVAILABLE' || s.status === 'INSPECTION' || s.status === 'RETIRED' ? '—' : <StatusBadge code={s.display.code} />}</td>
                <td>{s.wagon?.number ?? '—'}</td>
                <td>{s.reuse_count}/{s.max_reuse_cycles}</td>
                <td className="ink-3">{ago(s.last_verified_at)}</td>
                <td className="whitespace-nowrap">
                  <span className="flex flex-wrap gap-1">
                    {s.status === 'AVAILABLE' && can('seals.install') ? <Button size="sm" variant="outline" onClick={() => setAct({ kind: 'assign', seal: s })}>Assign to wagon</Button> : null}
                    {s.wagon && can('authorizations.request') ? <Button size="sm" variant="outline" onClick={() => setAct({ kind: 'auth', seal: s })}>Request opening</Button> : null}
                    {s.wagon && can('seals.remove') ? <Button size="sm" variant="outline" onClick={() => setAct({ kind: 'remove', seal: s })}>Remove</Button> : null}
                    {s.status === 'INSPECTION' && can('seals.manage') ? <Button size="sm" onClick={() => setAct({ kind: 'inspect', seal: s })}>Inspect</Button> : null}
                    {(s.status === 'AVAILABLE' || s.status === 'INACTIVE') && can('seals.manage') ? (
                      <Button size="sm" variant="ghost" onClick={() => run(() => api(`/api/seals/${s.id}/status`, { body: { active: s.status !== 'AVAILABLE' } }), `${s.serial} ${s.status === 'AVAILABLE' ? 'deactivated' : 'activated'}`)}>
                        {s.status === 'AVAILABLE' ? 'Deactivate' : 'Activate'}
                      </Button>) : null}
                  </span>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
      <RegisterModal open={reg} onClose={() => setReg(false)} onDone={(m) => { setMsg(m); seals.reload() }} />
      {act ? <ActionModal act={act} onClose={() => setAct(null)} run={run} /> : null}
    </div>
  )
}

function RegisterModal({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: (m: string) => void }) {
  const [f, setF] = useState({ serial: '', seal_uid: '', hw_version: 'A' })
  const [res, setRes] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      const r = await api('/api/seals', { body: f })
      setRes(r)
      onDone(`Seal ${r.serial} registered`)
    } catch (e: any) {
      setErr(e.message)
    }
  }
  return (
    <Modal open={open} onClose={() => { setRes(null); onClose() }} title="Register a seal">
      {res ? (
        <div className="space-y-2 text-sm">
          <p>Write these provisioning values to the seal now. The device key is shown only once and is not displayed again.</p>
          <pre className="surface-2 overflow-x-auto rounded p-3 text-xs">{JSON.stringify(res.provisioning, null, 2)}</pre>
          <Button onClick={() => { setRes(null); onClose() }}>Done</Button>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-3">
          <Field label="Printed serial (also encoded in the QR label)"><Input required value={f.serial} onChange={(e) => setF({ ...f, serial: e.target.value })} placeholder="RR-ES-00061" /></Field>
          <Field label="NFC tag UID" hint="Read from the tag with the officer app or a desktop reader"><Input required value={f.seal_uid} onChange={(e) => setF({ ...f, seal_uid: e.target.value })} placeholder="04A1B2C3D4E5F6" /></Field>
          <Field label="Hardware version">
            <Select value={f.hw_version} onChange={(e) => setF({ ...f, hw_version: e.target.value })}>
              <option value="A">A: student prototype</option><option value="B">B: industrial</option>
            </Select>
          </Field>
          <ErrorNote error={err} />
          <Button type="submit">Register seal</Button>
        </form>
      )}
    </Modal>
  )
}

function ActionModal({ act, onClose, run }: { act: { kind: string; seal: any }; onClose: () => void; run: (fn: () => Promise<unknown>, ok: string) => Promise<void> }) {
  const s = act.seal
  const wagons = useFetch<any[]>(act.kind === 'assign' ? '/api/wagons?status=UNSEALED' : null)
  const stations = useFetch<any[]>(act.kind === 'auth' ? '/api/stations' : null)
  const [v, setV] = useState<any>({ reason: '', notes: '', passed: true })
  const go = async (e: React.FormEvent) => {
    e.preventDefault()
    if (act.kind === 'assign') await run(() => api(`/api/seals/${s.id}/assign`, { body: { wagon_id: Number(v.wagon_id) } }), `${s.serial} bound to wagon; installation record signed`)
    if (act.kind === 'auth') await run(() => api('/api/authorizations', { body: { seal_id: s.id, station_id: Number(v.station_id), reason: v.reason } }), 'Opening requested; waiting for approval')
    if (act.kind === 'remove') await run(() => api(`/api/seals/${s.id}/remove`, { body: { reason: v.reason, authorization_code: v.code || null } }), `${s.serial} removed and sent for inspection`)
    if (act.kind === 'inspect') await run(() => api(`/api/seals/${s.id}/inspect`, { body: { passed: v.passed, notes: v.notes } }), v.passed ? `${s.serial} approved for reuse` : `${s.serial} retired`)
    onClose()
  }
  const title = { assign: 'Assign seal to wagon', auth: 'Request an authorized opening', remove: 'Remove seal', inspect: 'Inspect returned seal' }[act.kind] ?? ''
  return (
    <Modal open onClose={onClose} title={`${title}: ${s.serial}`}>
      <form onSubmit={go} className="space-y-3">
        {act.kind === 'assign' ? (
          <Field label="Wagon without a seal">
            <Select required value={v.wagon_id ?? ''} onChange={(e) => setV({ ...v, wagon_id: e.target.value })}>
              <option value="" disabled>Choose a wagon</option>
              {wagons.data?.map((w) => <option key={w.id} value={w.id}>{w.number} · {w.train_number} pos {w.position}</option>)}
            </Select>
          </Field>
        ) : null}
        {act.kind === 'auth' ? (
          <>
            <Field label="Station where the wagon will be opened" hint="The seal only honours the approval inside this station's geofence">
              <Select required value={v.station_id ?? ''} onChange={(e) => setV({ ...v, station_id: e.target.value })}>
                <option value="" disabled>Choose a station</option>
                {stations.data?.map((x) => <option key={x.id} value={x.id}>{x.name} ({x.code})</option>)}
              </Select>
            </Field>
            <Field label="Reason"><Input required value={v.reason} onChange={(e) => setV({ ...v, reason: e.target.value })} placeholder="Customs inspection" /></Field>
          </>
        ) : null}
        {act.kind === 'remove' ? (
          <>
            <Field label="Reason"><Input required value={v.reason} onChange={(e) => setV({ ...v, reason: e.target.value })} placeholder="Destination de-sealing" /></Field>
            <Field label="Approved authorization code" hint="Required. At destination, Complete journey de-seals the whole rake instead"><Input required value={v.code ?? ''} onChange={(e) => setV({ ...v, code: e.target.value })} placeholder="AUTH-2026-000001" /></Field>
          </>
        ) : null}
        {act.kind === 'inspect' ? (
          <>
            {s.tamper_latched ? <p className="text-sm text-danger">This seal recorded tampering. Approving reuse clears its current state only; the history stays on record.</p> : null}
            <Field label="Result">
              <Select value={v.passed ? 'pass' : 'fail'} onChange={(e) => setV({ ...v, passed: e.target.value === 'pass' })}>
                <option value="pass">Passed: return to service</option><option value="fail">Failed: retire seal</option>
              </Select>
            </Field>
            <Field label="Inspection notes"><Input value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} placeholder="Cable loop replaced, enclosure gasket OK" /></Field>
          </>
        ) : null}
        <div className="flex justify-end gap-2"><Button variant="outline" type="button" onClick={onClose}>Cancel</Button><Button type="submit">{title}</Button></div>
      </form>
    </Modal>
  )
}
