import { useState } from 'react'
import { Button, Empty, ErrorNote, Field, Input, Loading, Modal, PageHeader, Panel, Select, SimTag, Stat, Table, useFetch } from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { ago, dt, humanize } from '../lib/format'
import { useLiveRefresh } from '../lib/live'

export default function Devices() {
  const { can } = useAuth()
  const [kind, setKind] = useState('SEAL_NODE')
  const devs = useFetch<any[]>(`/api/devices?kind=${kind}`, [kind])
  const gws = useFetch<any[]>('/api/gateways')
  const readers = useFetch<any[]>('/api/readers')
  const maint = useFetch<any[]>('/api/maintenance')
  const fw = useFetch<any[]>('/api/firmware')
  const syncs = useFetch<any[]>('/api/sync-records')
  useLiveRefresh(['device', 'sync', 'checkpoint'], () => { devs.reload(); gws.reload(); readers.reload(); syncs.reload() }, 1500)
  const [m, setM] = useState<any>(null)
  const d = devs.data ?? []
  const inService = d.filter((x) => x.seal && !['AVAILABLE', 'INSPECTION', 'RETIRED', 'INACTIVE'].includes(x.seal.status))
  return (
    <div className="space-y-5">
      <PageHeader title="Device health" sub="Battery, connectivity, firmware and maintenance for seals, train gateways and checkpoint readers." />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Seal nodes" value={d.length} />
        <Stat label="In service" value={inService.length} />
        <Stat label="Online now" value={inService.filter((x) => x.online).length} tone="#22C55E" />
        <Stat label="Below 20% battery" value={d.filter((x) => (x.battery_pct ?? 100) < 20).length} tone="#EAB308" />
        <Stat label="Retired" value={d.filter((x) => x.status === 'RETIRED').length} tone="#64748B" />
      </div>
      <Panel title="Devices" actions={
        <Select aria-label="Device type" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="SEAL_NODE">Seal nodes</option><option value="GATEWAY">Train gateways</option>
        </Select>}>
        {!devs.data ? <Loading /> : (
          <div className="max-h-[480px] overflow-y-auto">
            <Table head={['Device', 'HW / firmware', 'Seal', 'Status', 'Battery', 'Signal', 'Temp.', 'Last seen', 'Seq', '']} dense>
              {d.map((x) => (
                <tr key={x.id}>
                  <td className="font-semibold">{x.device_uid} {x.simulated ? <SimTag /> : null}</td>
                  <td>{x.hw_version} / {x.firmware_version}</td>
                  <td>{x.seal ? `${x.seal.serial} (${humanize(x.seal.status)})` : '—'}</td>
                  <td>{humanize(x.status)} · {x.online ? <span className="text-ok">online</span> : <span className="ink-3">offline</span>}</td>
                  <td>
                    {x.battery_pct != null ? (
                      <span className="flex items-center gap-2">
                        <span className="h-2 w-14 overflow-hidden rounded bg-[var(--surface-2)]"><span className="block h-full" style={{ width: `${x.battery_pct}%`, background: x.battery_pct < 20 ? '#EAB308' : '#22C55E' }} /></span>
                        {x.battery_pct.toFixed(0)}%
                      </span>) : '—'}
                  </td>
                  <td>{x.rssi != null ? `${x.rssi} dBm` : '—'}</td>
                  <td>{x.temp_c != null ? `${x.temp_c} °C` : '—'}</td>
                  <td className="ink-3">{ago(x.last_seen)}</td>
                  <td className="ink-3">{x.last_seq >= 0 ? x.last_seq : '—'}</td>
                  <td>{can('devices.manage') ? <Button size="sm" variant="outline" onClick={() => setM(x)}>Log maintenance</Button> : null}</td>
                </tr>
              ))}
            </Table>
          </div>
        )}
      </Panel>
      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="Train gateways" pad={false}>
          <Table head={['Gateway', 'Train', 'Cellular', 'GNSS', 'Last seen']} dense>
            {gws.data?.map((g) => <tr key={g.gateway_uid}><td className="font-semibold">{g.gateway_uid}</td><td>{g.train}</td>
              <td>{g.online && g.cellular_online ? 'Connected' : 'No link'}</td><td>{g.gps_fix ? 'Fix' : 'No fix'}</td><td className="ink-3">{ago(g.last_seen)}</td></tr>)}
          </Table>
        </Panel>
        <Panel title="Checkpoint readers" pad={false}>
          <Table head={['Reader', 'Type', 'Station', 'Health', 'Last heartbeat']} dense>
            {readers.data?.map((r) => <tr key={r.reader_uid}><td className="font-semibold">{r.reader_uid}</td><td>{humanize(r.kind)}</td><td>{r.station ?? '—'}</td>
              <td className={r.status === 'FAULT' ? 'font-semibold text-danger' : ''}>{humanize(r.status)}</td><td className="ink-3">{ago(r.last_heartbeat)}</td></tr>)}
          </Table>
        </Panel>
        <Panel title="Offline synchronisation history" pad={false}>
          {syncs.data?.length ? (
            <Table head={['Source', 'Synced', 'Received', 'Accepted', 'Duplicates', 'Rejected', 'Oldest event']} dense>
              {syncs.data.map((s, i) => <tr key={i}><td>{s.source}</td><td className="ink-3">{ago(s.started_at)}</td><td>{s.received}</td><td>{s.accepted}</td><td>{s.duplicates}</td><td>{s.rejected}</td><td className="ink-3">{dt(s.oldest)}</td></tr>)}
            </Table>
          ) : <Empty>No synchronisations yet. Disconnect and restore the network in the simulator to create one.</Empty>}
        </Panel>
        <Panel title="Signed firmware releases" pad={false}>
          <Table head={['Version', 'Hardware', 'SHA-256', 'Notes']} dense>
            {fw.data?.map((f) => <tr key={f.version + f.hw_version}><td className="font-semibold">{f.version}</td><td>{f.hw_version}</td><td className="ink-3">{f.sha256.slice(0, 16)}…</td><td>{f.notes}</td></tr>)}
          </Table>
        </Panel>
      </div>
      <Panel title="Maintenance history" pad={false}>
        <div className="max-h-[360px] overflow-y-auto">
          <Table head={['Date', 'Seal', 'Device', 'Action', 'Result', 'By', 'Notes']} dense>
            {maint.data?.map((r) => <tr key={r.id}><td className="ink-3 whitespace-nowrap">{dt(r.created_at)}</td><td>{r.seal ?? '—'}</td><td>{r.device ?? '—'}</td><td>{humanize(r.action)}</td><td>{r.result}</td><td>{r.user}</td><td className="ink-2">{r.notes}</td></tr>)}
          </Table>
        </div>
      </Panel>
      {m ? <MaintModal d={m} fw={fw.data ?? []} onClose={() => setM(null)} onDone={() => { devs.reload(); maint.reload() }} /> : null}
    </div>
  )
}

function MaintModal({ d, fw, onClose, onDone }: { d: any; fw: any[]; onClose: () => void; onDone: () => void }) {
  const [v, setV] = useState({ action: 'INSPECT', notes: '', firmware_version: '' })
  const [err, setErr] = useState<string | null>(null)
  return (
    <Modal open onClose={onClose} title={`Maintenance: ${d.device_uid}`}>
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault()
        try { await api('/api/maintenance', { body: { device_id: d.id, ...v, firmware_version: v.firmware_version || null } }); onDone(); onClose() } catch (x: any) { setErr(x.message) }
      }}>
        <Field label="Action">
          <Select value={v.action} onChange={(e) => setV({ ...v, action: e.target.value })}>
            <option value="INSPECT">Inspection</option><option value="BATTERY_REPLACE">Battery replaced</option><option value="REPAIR">Repair</option>
            <option value="FIRMWARE_UPDATE">Firmware update</option><option value="MAINTENANCE_MODE">Take out of service</option><option value="ACTIVATE">Return to service</option><option value="RETIRE">Retire device</option>
          </Select>
        </Field>
        {v.action === 'FIRMWARE_UPDATE' ? (
          <Field label="Signed release" hint="Only releases signed for this hardware version can be installed">
            <Select required value={v.firmware_version} onChange={(e) => setV({ ...v, firmware_version: e.target.value })}>
              <option value="" disabled>Choose a release</option>{fw.filter((f) => f.hw_version === d.hw_version).map((f) => <option key={f.version}>{f.version}</option>)}
            </Select>
          </Field>
        ) : null}
        <Field label="Notes"><Input value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} /></Field>
        <ErrorNote error={err} />
        <Button type="submit">Save maintenance record</Button>
      </form>
    </Modal>
  )
}
