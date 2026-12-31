import { useState } from 'react'
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis,
} from 'recharts'
import { Loading, PageHeader, Panel, Select, Stat, useFetch } from '../components/ui'
import { humanize, inr } from '../lib/format'

const tip = { contentStyle: { background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 8 } }
const axis = { stroke: 'var(--ink-3)', fontSize: 12 }

export default function Analytics() {
  const [days, setDays] = useState('90')
  const a = useFetch<any>(`/api/analytics/summary?days=${days}`, [days])
  const an = useFetch<any>('/api/analytics/anomalies')
  const d = a.data
  return (
    <div className="space-y-5">
      <PageHeader title="Analytics" sub={d?.note}
        actions={<Select aria-label="Period" value={days} onChange={(e) => setDays(e.target.value)}><option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="90">Last 90 days</option></Select>} />
      {!d ? <Loading /> : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
            <Stat label="Alerts" value={d.total_alerts} />
            <Stat label="Incidents" value={d.total_incidents} />
            <Stat label="Average response" value={d.avg_response_min != null ? `${d.avg_response_min} min` : '—'} sub="Raised to acknowledged" />
            <Stat label="Average resolution" value={d.avg_resolution_min != null ? `${Math.round(d.avg_resolution_min)} min` : '—'} />
            <Stat label="False alarm rate" value={d.false_alarm_rate != null ? `${(d.false_alarm_rate * 100).toFixed(1)}%` : '—'} sub="Of closed alerts" />
            <Stat label="Cargo verified intact" value={inr(d.officer_entered_protected_value_inr)} sub="Officer-entered values only" />
          </div>
          <Panel title="Alerts per day">
            <div className="h-[260px]">
              <ResponsiveContainer>
                <AreaChart data={d.by_day}>
                  <CartesianGrid stroke="var(--line)" vertical={false} />
                  <XAxis dataKey="date" {...axis} minTickGap={30} /><YAxis allowDecimals={false} {...axis} /><Tooltip {...tip} /><Legend />
                  <Area dataKey="tamper" name="Tamper" stackId="1" stroke="#EF4444" fill="#EF4444" fillOpacity={.5} />
                  <Area dataKey="suspicious" name="Suspicious" stackId="1" stroke="#F97316" fill="#F97316" fillOpacity={.4} />
                  <Area dataKey="other" name="Other" stackId="1" stroke="#64748B" fill="#64748B" fillOpacity={.3} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </Panel>
          <div className="grid gap-5 lg:grid-cols-2">
            <Panel title="Theft-prone stations (tamper alerts)">
              <div className="h-[300px]">
                <ResponsiveContainer>
                  <BarChart data={d.by_station} layout="vertical" margin={{ left: 30 }}>
                    <XAxis type="number" allowDecimals={false} {...axis} /><YAxis type="category" dataKey="station" width={140} {...axis} />
                    <Tooltip {...tip} /><Bar dataKey="count" name="Tamper alerts" fill="#EF4444" radius={[0, 4, 4, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Panel>
            <Panel title="Risk by route">
              <div className="h-[300px]">
                <ResponsiveContainer>
                  <BarChart data={d.by_route}>
                    <CartesianGrid stroke="var(--line)" vertical={false} />
                    <XAxis dataKey="route" {...axis} interval={0} tickFormatter={(v) => String(v).split(' ')[0]} /><YAxis allowDecimals={false} {...axis} />
                    <Tooltip {...tip} /><Bar dataKey="count" name="Tamper alerts" fill="#2563EB" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Panel>
            <Panel title="Tamper alerts by hour of day">
              <div className="h-[240px]">
                <ResponsiveContainer>
                  <BarChart data={d.by_hour}>
                    <XAxis dataKey="hour" {...axis} /><YAxis allowDecimals={false} {...axis} /><Tooltip {...tip} />
                    <Bar dataKey="count" name="Alerts" fill="#14B8A6" radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Panel>
            <Panel title="Alert types">
              <ul className="space-y-1.5 text-sm">
                {d.by_type.map((t: any) => (
                  <li key={t.type} className="flex items-center gap-2">
                    <span className="w-[230px] shrink-0 truncate">{humanize(t.type)}</span>
                    <span className="h-2.5 rounded bg-electric" style={{ width: `${(t.count / d.by_type[0].count) * 100}%`, maxWidth: '55%' }} />
                    <span className="ink-3">{t.count}</span>
                  </li>
                ))}
              </ul>
            </Panel>
          </div>
        </>
      )}
      <Panel title="Vibration anomaly model (experimental, not used for alerting)">
        {!an.data ? <Loading /> : an.data.status !== 'ok' ? <p className="ink-2 text-sm">Not enough vibration records to train ({an.data.samples}).</p> : (
          <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
            <div className="h-[300px]">
              <ResponsiveContainer>
                <ScatterChart>
                  <CartesianGrid stroke="var(--line)" />
                  <XAxis type="number" dataKey="dom_freq_hz" name="Dominant frequency" unit=" Hz" {...axis} />
                  <YAxis type="number" dataKey="rms_g" name="RMS acceleration" unit=" g" {...axis} />
                  <ZAxis range={[24, 24]} /><Tooltip {...tip} /><Legend />
                  <Scatter name="Normal per model" data={an.data.points.filter((p: any) => !p.anomaly)} fill="#14B8A6" fillOpacity={.5} />
                  <Scatter name="Anomaly per model" data={an.data.points.filter((p: any) => p.anomaly)} fill="#EF4444" />
                </ScatterChart>
              </ResponsiveContainer>
            </div>
            <div className="ink-2 space-y-2 text-sm">
              <p>An Isolation Forest is trained on {an.data.samples} vibration feature records: RMS, peak, dominant frequency, duration and speed. It flagged {an.data.flagged} of them.</p>
              <p>It agrees with the rule engine on {(an.data.agreement_with_rules * 100).toFixed(1)}% of records.</p>
              <p className="ink-3">{an.data.note} Before it could feed alerts, it would need labelled field recordings from moving and halted wagons across wagon types, track classes and seasons, including staged tampering trials.</p>
            </div>
          </div>
        )}
      </Panel>
    </div>
  )
}
