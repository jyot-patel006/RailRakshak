import { Gauge, MapPin, RadioTower, Satellite } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { MapContainer, Polyline, TileLayer, CircleMarker, Tooltip } from 'react-leaflet'
import { Legend, TrainRake } from '../components/TrainRake'
import { Empty, Loading, PageHeader, Panel, SimTag, StatusBadge, useFetch } from '../components/ui'
import { WagonPanel } from '../components/WagonPanel'
import { ago, coord, humanize } from '../lib/format'
import { useT } from '../lib/i18n'
import { useLiveRefresh } from '../lib/live'

export default function Trains() {
  const { t } = useT()
  const { id } = useParams()
  const nav = useNavigate()
  const list = useFetch<any[]>('/api/trains')
  const tid = id ? Number(id) : list.data?.[0]?.id
  const train = useFetch<any>(tid ? `/api/trains/${tid}` : null, [tid])
  const routes = useFetch<any[]>('/api/routes')
  const [sel, setSel] = useState<number | null>(null)
  useEffect(() => setSel(null), [tid])
  useLiveRefresh(['train', 'wagon', 'alert', 'checkpoint', 'device', 'sync'], () => { train.reload(); list.reload() }, 700)
  const tr = train.data
  const route = routes.data?.find((r) => r.id === tr?.route?.id)
  return (
    <div className="space-y-5">
      <PageHeader title={t('Live trains')} sub="Choose a train to see its rake, its position and the seal on every wagon." />
      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Trains">
        {list.data?.map((x) => (
          <button key={x.id} role="tab" aria-selected={x.id === tid} onClick={() => nav(`/app/trains/${x.id}`)}
            className={`rounded-lg border px-3 py-2 text-left text-sm ${x.id === tid ? 'border-electric bg-electric/10' : 'line surface hover:bg-[var(--surface-2)]'}`}>
            <span className="font-display block text-lg font-bold">{x.number}</span>
            <span className="ink-3 text-xs">{humanize(x.status)} · {Object.entries(x.status_counts ?? {}).filter(([k]) => k !== 'INTACT').map(([k, v]) => `${v} ${humanize(k).toLowerCase()}`).join(', ') || 'all clear'}</span>
          </button>
        ))}
      </div>
      {!tr ? <Loading /> : (
        <>
          <Panel title={<span className="flex flex-wrap items-center gap-3">{tr.number} <span className="ink-2 font-sans text-sm font-normal">{tr.name}</span> {tr.simulated ? <SimTag /> : null}</span>}
            actions={<Legend />}>
            <div className="mb-4 grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-5">
              <Info icon={<Gauge size={15} />} k="Status" v={`${humanize(tr.status)} · ${tr.speed_kmh} km/h`} />
              <Info icon={<MapPin size={15} />} k="Section" v={`${tr.last_station?.name ?? tr.origin?.name} to ${tr.next_station?.name ?? tr.destination?.name}`} />
              <Info icon={<MapPin size={15} />} k="Progress" v={`${tr.progress_km} of ${tr.route?.distance_km} km`} />
              <Info icon={<Satellite size={15} />} k="Position" v={`${coord(tr.lat, tr.lon)} (${humanize(tr.position_source)}, ${ago(tr.position_at)})`} />
              <Info icon={<RadioTower size={15} />} k="Gateway" v={tr.gateway ? `${tr.gateway.uid} · ${tr.gateway.online ? 'online' : 'offline'} · GNSS ${tr.gateway.gps_fix ? 'fix' : 'no fix'}` : 'None'} />
            </div>
            <TrainRake wagons={tr.wagons} selected={sel} onSelect={setSel} gatewayOnline={tr.gateway?.online} number={tr.number} />
            <p className="ink-3 mt-1 text-xs">Select a wagon to see its seal, battery, network, location and full event timeline.</p>
          </Panel>
          <div className="grid gap-5 lg:grid-cols-[1fr_440px]">
            <Panel title="Wagons" pad={false}>
              <div className="max-h-[560px] overflow-y-auto">
                <table className="w-full text-sm">
                  <thead className="ink-3 sticky top-0 bg-[var(--surface)] text-left text-[13px]"><tr>
                    <th className="px-3 py-2">#</th><th className="px-3 py-2">{t('Wagon')}</th><th className="px-3 py-2">{t('Seal')}</th>
                    <th className="px-3 py-2">Status</th><th className="px-3 py-2">{t('Battery')}</th><th className="px-3 py-2">Last seen</th></tr></thead>
                  <tbody>
                    {tr.wagons.map((w: any) => (
                      <tr key={w.id} onClick={() => setSel(w.id)} className={`cursor-pointer border-t line ${sel === w.id ? 'bg-electric/10' : 'hover:bg-[var(--surface-2)]'}`}>
                        <td className="px-3 py-1.5">{w.position}</td>
                        <td className="px-3 py-1.5 font-medium">{w.number}<div className="ink-3 text-xs">{w.wagon_type} · {w.cargo}</div></td>
                        <td className="px-3 py-1.5">{w.seal?.serial ?? '—'}</td>
                        <td className="px-3 py-1.5"><StatusBadge code={w.status.code} /></td>
                        <td className="px-3 py-1.5">{w.device?.battery_pct != null ? `${w.device.battery_pct.toFixed(0)}%` : '—'}</td>
                        <td className="ink-3 px-3 py-1.5">{ago(w.device?.last_seen)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
            <Panel title={sel ? 'Wagon detail' : 'Journey'}>
              {sel ? <WagonPanel wagonId={sel} /> : route ? (
                <div className="space-y-3">
                  <MapContainer key={route.id} bounds={route.stops.map((s: any) => [s.lat, s.lon])} style={{ height: 300, borderRadius: 10 }}>
                    <TileLayer attribution="&copy; OpenStreetMap contributors" url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
                    <Polyline positions={route.stops.map((s: any) => [s.lat, s.lon])} pathOptions={{ color: '#2563EB', weight: 4, opacity: .5 }} />
                    {tr.track?.length > 1 ? <Polyline positions={tr.track} pathOptions={{ color: '#14B8A6', weight: 4 }} /> : null}
                    {route.stops.map((s: any) => (
                      <CircleMarker key={s.code} center={[s.lat, s.lon]} radius={6} pathOptions={{ color: s.is_checkpoint ? '#14B8A6' : '#94A3B8', fillColor: '#0B1220', fillOpacity: 1 }}>
                        <Tooltip>{s.name} · km {s.km}{s.is_checkpoint ? ' · RFID checkpoint' : ''}</Tooltip>
                      </CircleMarker>
                    ))}
                    {tr.lat != null ? <CircleMarker center={[tr.lat, tr.lon]} radius={9} pathOptions={{ color: '#fff', fillColor: '#2563EB', fillOpacity: 1, weight: 3 }}><Tooltip permanent>{tr.number}</Tooltip></CircleMarker> : null}
                  </MapContainer>
                  <ol className="space-y-1 text-sm">
                    {route.stops.map((s: any) => (
                      <li key={s.code} className={`flex justify-between ${tr.progress_km >= s.km ? '' : 'ink-3'}`}>
                        <span>{s.name}{s.is_checkpoint ? ' (checkpoint)' : ''}</span><span>km {s.km}</span>
                      </li>
                    ))}
                  </ol>
                </div>
              ) : <Empty>Route unavailable.</Empty>}
            </Panel>
          </div>
        </>
      )}
    </div>
  )
}

function Info({ icon, k, v }: { icon: React.ReactNode; k: string; v: string }) {
  return (
    <div>
      <div className="ink-3 flex items-center gap-1 text-xs">{icon}{k}</div>
      <div className="font-medium">{v}</div>
    </div>
  )
}
