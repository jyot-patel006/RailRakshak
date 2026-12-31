import { AlertOctagon, BatteryLow, KeyRound, ShieldAlert, ShieldCheck, ShieldQuestion, TrainFront, WifiOff } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { MapView } from '../components/MapView'
import { TrainRake } from '../components/TrainRake'
import { Empty, Loading, PageHeader, Panel, SeverityBadge, SimTag, Stat, useFetch } from '../components/ui'
import { ago, humanize } from '../lib/format'
import { useT } from '../lib/i18n'
import { useLiveRefresh } from '../lib/live'

export default function Dashboard() {
  const { t } = useT()
  const sum = useFetch<any>('/api/dashboard/summary')
  const trains = useFetch<any[]>('/api/trains')
  const map = useFetch<any>('/api/map?days=7')
  const routes = useFetch<any[]>('/api/routes')
  const stations = useFetch<any[]>('/api/stations')
  useLiveRefresh(['alert', 'alert_update', 'wagon', 'device', 'checkpoint', 'sync'], () => { sum.reload(); trains.reload() }, 600)
  useLiveRefresh(['train', 'alert'], map.reload, 1500)
  const s = sum.data
  if (!s) return <Loading />
  return (
    <div className="space-y-5">
      <PageHeader title={t('Dashboard')} sub="Seal status across every rake in service, refreshed as events arrive." />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8">
        <Stat label={t('Running trains')} value={`${s.running_trains}/${s.total_trains}`} icon={<TrainFront size={15} />} sub={`${s.active_wagons} wagons on the move`} />
        <Stat label={t('Seals in service')} value={s.seals_in_service} icon={<ShieldCheck size={15} />} sub={`${s.total_seals} registered`} />
        <Stat label="Intact" value={s.intact} tone="#22C55E" icon={<ShieldCheck size={15} />} />
        <Stat label="Tampered" value={s.tampered} tone="#EF4444" icon={<ShieldAlert size={15} />} />
        <Stat label="Missing" value={s.missing} tone="#A855F7" icon={<AlertOctagon size={15} />} />
        <Stat label="Suspicious" value={s.suspicious} tone="#F97316" icon={<ShieldQuestion size={15} />} />
        <Stat label="Low battery" value={s.low_battery} tone="#EAB308" icon={<BatteryLow size={15} />} />
        <Stat label="Offline" value={s.offline} tone="#64748B" icon={<WifiOff size={15} />} sub={s.authorized_open ? <span className="inline-flex items-center gap-1"><KeyRound size={12} /> {s.authorized_open} authorized open</span> : undefined} />
      </div>
      <div className="grid gap-5 xl:grid-cols-[1fr_400px]">
        <Panel title="Rakes in service" actions={<Link to="/app/trains" className="text-sm text-electric hover:underline">Open live trains</Link>}>
          {!trains.data ? <Loading /> : (
            <div className="space-y-5">
              {trains.data.map((tr) => (
                <div key={tr.id}>
                  <div className="mb-1 flex flex-wrap items-baseline gap-x-3 text-sm">
                    <Link to={`/app/trains/${tr.id}`} className="font-display text-lg font-bold hover:underline">{tr.number}</Link>
                    <span className="ink-2">{tr.origin?.name} to {tr.destination?.name}</span>
                    <span className="ink-3">{humanize(tr.status)}{tr.status === 'RUNNING' ? ` · ${tr.speed_kmh} km/h · next ${tr.next_station?.name ?? 'destination'}` : ''}</span>
                    {tr.simulated ? <SimTag /> : null}
                  </div>
                  <TrainRake wagons={tr.wagons} gatewayOnline={tr.gateway?.online} number={tr.number} />
                </div>
              ))}
            </div>
          )}
        </Panel>
        <Panel title={t('Live security alerts')} actions={<Link to="/app/alerts" className="text-sm text-electric hover:underline">{s.open_alerts} open</Link>} pad={false}>
          {s.recent_alerts.length === 0 ? <Empty>No open alerts. New alerts appear here as soon as they are raised.</Empty> : (
            <ul className="divide-y divide-[var(--line)]">
              {s.recent_alerts.map((a: any) => (
                <li key={a.id} className="rr-arrive px-4 py-2.5">
                  <div className="flex items-center gap-2"><SeverityBadge s={a.severity} /><span className="ink-3 text-xs">{ago(a.created_at)}</span>
                    {a.escalation_level ? <span className="text-xs font-semibold text-danger">Escalated L{a.escalation_level}</span> : null}</div>
                  <Link to={a.incident ? `/app/incidents/${a.incident.id}` : '/app/alerts'} className="mt-0.5 block text-sm font-semibold hover:underline">{a.title}</Link>
                  <div className="ink-3 text-xs">{a.train_number} {a.wagon_number ? `· wagon ${a.wagon_number}` : ''} · {a.assigned_officer?.name ?? 'Unassigned'}</div>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
      <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
        <Panel title="Security map, last 7 days" actions={<Link to="/app/map" className="text-sm text-electric hover:underline">Full map</Link>} pad={false}>
          <div className="p-2"><MapView data={map.data} routes={routes.data ?? []} stations={stations.data ?? []} height={340} /></div>
        </Panel>
        <Panel title="Alerts in the last 24 hours">
          {s.alerts_by_hour.length === 0 ? <Empty>No alerts in the last 24 hours.</Empty> : (
            <div className="h-[300px]">
              <ResponsiveContainer>
                <BarChart data={s.alerts_by_hour}>
                  <CartesianGrid stroke="var(--line)" vertical={false} />
                  <XAxis dataKey="hour" stroke="var(--ink-3)" fontSize={12} />
                  <YAxis allowDecimals={false} stroke="var(--ink-3)" fontSize={12} />
                  <Tooltip contentStyle={{ background: 'var(--surface)', border: '1px solid var(--line)' }} />
                  <Bar dataKey="count" name="Alerts" fill="#2563EB" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Panel>
      </div>
    </div>
  )
}
