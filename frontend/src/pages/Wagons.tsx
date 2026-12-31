import { useState } from 'react'
import { Empty, Input, Loading, Modal, PageHeader, Panel, Select, StatusBadge, STATUS, Table, useFetch } from '../components/ui'
import { WagonPanel } from '../components/WagonPanel'
import { ago } from '../lib/format'
import { useT } from '../lib/i18n'
import { useLiveRefresh } from '../lib/live'

export default function Wagons() {
  const { t } = useT()
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [train, setTrain] = useState('')
  const trains = useFetch<any[]>('/api/trains')
  const params = new URLSearchParams({ q, status, ...(train ? { train_id: train } : {}) })
  const rows = useFetch<any[]>(`/api/wagons?${params}`, [q, status, train])
  const [open, setOpen] = useState<number | null>(null)
  useLiveRefresh(['wagon', 'alert', 'device'], rows.reload, 800)
  return (
    <div>
      <PageHeader title={t('Wagons')} sub="Every wagon with its current seal and device status. Search by wagon number, seal serial, train or cargo." />
      <Panel>
        <div className="mb-3 grid gap-2 sm:grid-cols-[1fr_200px_220px]">
          <Input placeholder="Search wagon, seal, train or cargo" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search wagons" />
          <Select value={train} onChange={(e) => setTrain(e.target.value)} aria-label="Filter by train">
            <option value="">All trains</option>
            {trains.data?.map((x) => <option key={x.id} value={x.id}>{x.number}</option>)}
          </Select>
          <Select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filter by status">
            <option value="">All statuses</option>
            {Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{t(v.label)}</option>)}
          </Select>
        </div>
        {!rows.data ? <Loading /> : rows.data.length === 0 ? <Empty>No wagons match these filters. Clear the search or choose another status.</Empty> : (
          <Table head={['Wagon', 'Train', 'Pos.', 'Type', 'Cargo', 'Seal', 'Status', 'Battery', 'Network', 'Last verified']}>
            {rows.data.map((w) => (
              <tr key={w.id} className="cursor-pointer hover:bg-[var(--surface-2)]" onClick={() => setOpen(w.id)}>
                <td className="font-semibold"><button className="hover:underline" onClick={() => setOpen(w.id)}>{w.number}</button></td>
                <td>{w.train_number}</td><td>{w.position}</td><td>{w.wagon_type}</td><td>{w.cargo}</td>
                <td>{w.seal?.serial ?? '—'}</td><td><StatusBadge code={w.status.code} /></td>
                <td>{w.device?.battery_pct != null ? `${w.device.battery_pct.toFixed(0)}%` : '—'}</td>
                <td>{w.device ? (w.device.online ? 'Online' : `Offline ${ago(w.device.last_seen)}`) : '—'}</td>
                <td className="ink-3">{ago(w.seal?.last_verified_at)}</td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
      <Modal open={open != null} onClose={() => setOpen(null)} title="Wagon detail" wide>
        {open != null ? <WagonPanel wagonId={open} /> : null}
      </Modal>
    </div>
  )
}
