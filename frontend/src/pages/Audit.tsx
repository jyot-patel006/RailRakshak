import { ShieldCheck, ShieldX } from 'lucide-react'
import { useState } from 'react'
import { Button, Input, Loading, PageHeader, Panel, Table, useFetch } from '../components/ui'
import { api } from '../lib/api'
import { dt, humanize } from '../lib/format'

export default function Audit() {
  const [q, setQ] = useState('')
  const logs = useFetch<any[]>(`/api/audit?limit=400&q=${encodeURIComponent(q)}`, [q])
  const [v, setV] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const verify = async () => {
    setBusy(true)
    try { setV(await api('/api/integrity/verify')) } finally { setBusy(false); logs.reload() }
  }
  return (
    <div className="space-y-5">
      <PageHeader title="Audit log" sub="Every sign-in, approval, workflow step and simulator action. Records are append-only and hash-chained, so editing any row breaks the chain from that row on."
        actions={<Button busy={busy} onClick={verify}><ShieldCheck size={16} /> Verify integrity</Button>} />
      {v ? (
        <div className="grid gap-3 md:grid-cols-2">
          {[['Security event history', v.tamper_events], ['Audit log', v.audit_logs]].map(([name, r]: any) => (
            <div key={name} className={`surface flex items-start gap-3 rounded-xl p-4 ${r.intact ? '' : 'border-danger'}`}>
              {r.intact ? <ShieldCheck className="text-ok" /> : <ShieldX className="text-danger" />}
              <div>
                <div className="font-semibold">{name}: {r.intact ? 'chain intact' : `chain broken at record ${r.first_broken_id}`}</div>
                <div className="ink-3 text-sm">{r.records} records checked from genesis. Head hash {r.head}…</div>
              </div>
            </div>
          ))}
        </div>
      ) : null}
      <Panel>
        <Input className="mb-3" aria-label="Search audit log" placeholder="Search action, user or entity" value={q} onChange={(e) => setQ(e.target.value)} />
        {!logs.data ? <Loading /> : (
          <Table head={['Time', 'User', 'Action', 'Entity', 'Details', 'Hash']} dense>
            {logs.data.map((r) => (
              <tr key={r.id}>
                <td className="ink-3 whitespace-nowrap">{dt(r.ts)}</td><td>{r.username}</td><td className="font-medium">{humanize(r.action)}</td>
                <td>{r.entity ? `${r.entity} ${r.entity_id ?? ''}` : '—'}</td>
                <td className="ink-2 max-w-[50ch] truncate" title={r.details ?? ''}>{r.details}</td>
                <td className="ink-3" title={`previous ${r.prev_hash}`}>{r.hash}</td>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
    </div>
  )
}
