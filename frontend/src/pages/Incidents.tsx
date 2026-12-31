import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Empty, Loading, PageHeader, Panel, Select, SeverityBadge, SimTag, Table, useFetch } from '../components/ui'
import { ago, humanize } from '../lib/format'
import { useLiveRefresh } from '../lib/live'

export default function Incidents() {
  const [status, setStatus] = useState('')
  const [hist, setHist] = useState(false)
  const inc = useFetch<any[]>(`/api/incidents?${new URLSearchParams({ status, include_history: String(hist) })}`, [status, hist])
  useLiveRefresh(['incident', 'alert', 'alert_update'], inc.reload, 500)
  return (
    <div>
      <PageHeader title="Incidents" sub="High and critical alerts open an incident automatically. Each one moves from detection to a filed report." />
      <Panel>
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)} className="max-w-[260px]">
            <option value="">All statuses</option>
            <option value="DETECTED,ALERTED,ASSIGNED,ACKNOWLEDGED,INVESTIGATING,EVIDENCE_COLLECTED">In progress</option>
            <option value="RESOLVED,REPORTED">Closed</option>
          </Select>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={hist} onChange={(e) => setHist(e.target.checked)} /> Include synthetic history</label>
        </div>
        {!inc.data ? <Loading /> : inc.data.length === 0 ? <Empty>No incidents. A critical simulator scenario, such as cutting a seal cable, opens one.</Empty> : (
          <Table head={['Incident', 'Severity', 'Train / wagon', 'Station', 'Officer', 'Opened', 'Stage', 'Outcome']}>
            {inc.data.map((i) => (
              <tr key={i.id}>
                <td><Link to={`/app/incidents/${i.id}`} className="font-semibold hover:underline">{i.title}</Link>
                  <div className="ink-3 text-xs">{i.code} {i.simulated ? <SimTag /> : null}</div></td>
                <td><SeverityBadge s={i.severity} /></td>
                <td className="text-[13px]">{i.train_number}<div className="ink-3">{i.wagon_number}</div></td>
                <td>{i.station?.name ?? '—'}</td>
                <td>{i.assigned_officer?.name ?? 'Unassigned'}</td>
                <td className="ink-3">{ago(i.created_at)}</td>
                <td>{humanize(i.status)}</td>
                <td>{humanize(i.outcome)}</td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
    </div>
  )
}
