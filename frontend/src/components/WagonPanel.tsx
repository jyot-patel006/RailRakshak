import { Battery, MapPin, Radio, ShieldCheck } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Line, LineChart, ResponsiveContainer, Tooltip, YAxis } from 'recharts'
import { ago, coord, dt, humanize } from '../lib/format'
import { useT } from '../lib/i18n'
import { useLiveRefresh } from '../lib/live'
import { Empty, Loading, SeverityBadge, SimTag, StatusBadge, useFetch } from './ui'

const CLS_COLOR: Record<string, string> = {
  TAMPER: '#EF4444', SUSPICIOUS: '#F97316', AUTHORIZED: '#2563EB', NORMAL: '#22C55E', INFO: '#64748B',
}

export function Timeline({ events }: { events: any[] }) {
  if (!events.length) return <Empty>No events recorded for this wagon yet.</Empty>
  return (
    <ol className="relative ml-2 border-l-2 line">
      {events.map((e) => (
        <li key={e.id} className="relative mb-3 pl-4">
          <span aria-hidden className="absolute top-1.5 -left-[7px] h-3 w-3 rounded-full border-2"
            style={{ background: CLS_COLOR[e.classification] ?? '#64748B', borderColor: 'var(--surface)' }} />
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="font-semibold">{humanize(e.event_type)}</span>
            <span className="text-xs font-semibold" style={{ color: CLS_COLOR[e.classification] }}>{humanize(e.classification)}</span>
            {e.buffered ? <span className="rounded bg-amber-500/15 px-1.5 text-[11px] font-semibold text-amber-600 dark:text-amber-400" title="Stored on the device during an outage and synchronised later">Synced from offline storage</span> : null}
            {!e.signature_valid ? <span className="rounded bg-red-500/15 px-1.5 text-[11px] font-semibold text-red-500">Signature failed</span> : null}
          </div>
          <div className="ink-2 text-[13px]">{e.detail}</div>
          <div className="ink-3 text-xs">
            Device time {dt(e.device_ts)}{e.buffered ? ` · received ${dt(e.received_at)}` : ''} · via {humanize(e.via)}
            {e.nearest_station ? ` · near ${e.nearest_station.name}` : ''}{e.location_source ? ` (${humanize(e.location_source)})` : ''}
          </div>
        </li>
      ))}
    </ol>
  )
}

export function WagonPanel({ wagonId }: { wagonId: number }) {
  const { t } = useT()
  const { data: w, reload, loading } = useFetch<any>(`/api/wagons/${wagonId}`)
  useLiveRefresh(['wagon', 'event', 'alert'], reload, 500)
  if (loading && !w) return <Loading />
  if (!w) return <Empty>Wagon not found.</Empty>
  const loc = w.timeline.find((e: any) => e.lat != null)
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-2xl font-bold">{t('Wagon')} {w.number}</h3>
          <div className="ink-2 text-sm">{w.wagon_type} · position {w.position} · {w.cargo}</div>
        </div>
        <StatusBadge code={w.status.code} />
      </div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
        <Item k={t('Seal')} v={w.seal ? <Link className="text-electric hover:underline" to={`/app/seals?q=${w.seal.serial}`}>{w.seal.serial}</Link> : 'None installed'} />
        <Item k={t('Train')} v={w.train_number ?? '—'} />
        <Item k={t('Origin')} v={w.origin?.name} />
        <Item k={t('Destination')} v={w.destination?.name} />
        <Item k={<><Battery size={14} /> {t('Battery')}</>} v={w.device?.battery_pct != null ? `${w.device.battery_pct.toFixed(0)}%` : '—'} />
        <Item k={<><Radio size={14} /> Network</>} v={w.device ? (w.device.online ? `Online · last seen ${ago(w.device.last_seen)}` : `Offline since ${ago(w.device.last_seen)}`) : '—'} />
        <Item k={<><MapPin size={14} /> {t('Location')}</>} v={loc ? `${coord(loc.lat, loc.lon)} (${humanize(loc.location_source)}${loc.accuracy_m ? `, ±${Math.round(loc.accuracy_m)} m` : ''})` : 'Unavailable'} />
        <Item k={<><ShieldCheck size={14} /> Last verified</>} v={w.seal?.last_verified_at ? `${dt(w.seal.last_verified_at)}${w.seal.last_verified_station ? ' at ' + w.seal.last_verified_station.name : ''}` : 'Not yet verified'} />
      </dl>
      {w.device?.simulated ? <SimTag /> : null}
      {w.battery_history?.length > 2 ? (
        <div className="h-16" aria-label="Battery history">
          <ResponsiveContainer>
            <LineChart data={w.battery_history}>
              <YAxis domain={[0, 100]} hide />
              <Tooltip formatter={(v) => `${Number(v).toFixed(1)}%`} labelFormatter={() => 'Battery'} />
              <Line dataKey="battery_pct" stroke="#14B8A6" dot={false} strokeWidth={2} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      ) : null}
      {w.alerts.length ? (
        <div>
          <h4 className="mb-1 text-base font-semibold">Alerts on this wagon</h4>
          <ul className="space-y-1 text-sm">
            {w.alerts.slice(0, 5).map((a: any) => (
              <li key={a.id} className="flex items-center gap-2">
                <SeverityBadge s={a.severity} />
                <Link to={a.incident ? `/app/incidents/${a.incident.id}` : '/app/alerts'} className="truncate hover:underline">{a.title}</Link>
                <span className="ink-3 ml-auto shrink-0 text-xs">{humanize(a.status)}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div>
        <h4 className="mb-2 text-base font-semibold">{t('Timeline')}</h4>
        <Timeline events={w.timeline} />
      </div>
    </div>
  )
}

function Item({ k, v }: { k: React.ReactNode; v: React.ReactNode }) {
  return (
    <div>
      <dt className="ink-3 flex items-center gap-1 text-xs">{k}</dt>
      <dd className="font-medium">{v ?? '—'}</dd>
    </div>
  )
}
