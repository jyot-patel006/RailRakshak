import { FileSpreadsheet, FileText } from 'lucide-react'
import { useState } from 'react'
import { Button, Empty, ErrorNote, Field, Loading, PageHeader, Panel, Select, Table, useFetch } from '../components/ui'
import { download } from '../lib/api'

export default function Reports() {
  const types = useFetch<any[]>('/api/reports/types')
  const [kind, setKind] = useState('daily_security')
  const [days, setDays] = useState('0')
  const preview = useFetch<any>(`/api/reports/${kind}?fmt=json&days=${days}`, [kind, days])
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState('')
  const get = async (fmt: 'pdf' | 'xlsx') => {
    setErr(null)
    setBusy(fmt)
    try { await download(`/api/reports/${kind}?fmt=${fmt}&days=${days}`, `railrakshak-${kind}.${fmt}`) } catch (e: any) { setErr(e.message) } finally { setBusy('') }
  }
  const p = preview.data
  return (
    <div className="space-y-5">
      <PageHeader title="Reports" sub="MIS reports generated from live records. Every download is entered in the audit log." />
      <Panel>
        <div className="grid items-end gap-3 md:grid-cols-[1fr_200px_auto_auto]">
          <Field label="Report">
            <Select value={kind} onChange={(e) => setKind(e.target.value)}>{types.data?.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}</Select>
          </Field>
          <Field label="Period">
            <Select value={days} onChange={(e) => setDays(e.target.value)}>
              <option value="0">Report default</option><option value="1">Last 24 hours</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="90">Last 90 days</option>
            </Select>
          </Field>
          <Button busy={busy === 'pdf'} onClick={() => get('pdf')}><FileText size={16} /> Download PDF</Button>
          <Button busy={busy === 'xlsx'} variant="outline" onClick={() => get('xlsx')}><FileSpreadsheet size={16} /> Download Excel</Button>
        </div>
        <ErrorNote error={err} />
      </Panel>
      <Panel title={p ? `${p.title}, last ${p.days} day(s)` : 'Preview'}>
        {!p ? <Loading /> : (
          <>
            <ul className="ink-2 mb-3 flex flex-wrap gap-x-6 text-sm">{p.summary.map((s: string) => <li key={s}>{s}</li>)}</ul>
            {p.rows.length === 0 ? <Empty>No records in this period.</Empty> : (
              <Table head={p.head} dense>
                {p.rows.slice(0, 50).map((r: any[], i: number) => <tr key={i}>{r.map((c, j) => <td key={j}>{c ?? '—'}</td>)}</tr>)}
              </Table>
            )}
            {p.rows.length > 50 ? <p className="ink-3 mt-2 text-xs">Showing 50 of {p.rows.length} rows. Download the report for the full table.</p> : null}
          </>
        )}
      </Panel>
    </div>
  )
}
