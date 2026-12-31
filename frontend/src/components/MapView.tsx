import L from 'leaflet'
import { CircleMarker, MapContainer, Marker, Polyline, Popup, TileLayer, Tooltip } from 'react-leaflet'
import { Link } from 'react-router-dom'
import { dt, humanize } from '../lib/format'
import { SEVERITY } from './ui'

const trainIcon = (color: string, label: string) =>
  L.divIcon({
    className: '',
    iconSize: [30, 30],
    iconAnchor: [15, 15],
    html: `<div style="width:30px;height:30px;border-radius:9px;background:#102A43;border:3px solid ${color};display:grid;place-items:center;color:#fff;font:700 11px Barlow" aria-label="${label}">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><rect x="4" y="3" width="16" height="16" rx="2"/><path d="M4 11h16M12 3v8M8 19l-2 3M16 19l2 3"/><circle cx="8.5" cy="15" r=".5"/><circle cx="15.5" cy="15" r=".5"/></svg></div>`,
  })

export type MapData = {
  trains: any[]
  alerts: any[]
  risk: { station_id: number; count: number }[]
  last_known: { device_uid: string; lat: number; lon: number; at: string }[]
  checkpoints: any[]
}

function trainColor(t: any) {
  const c = t.status_counts ?? {}
  if (c.TAMPERED || c.MISSING) return '#EF4444'
  if (c.SUSPICIOUS) return '#F97316'
  if (t.gateway && !t.gateway.online) return '#64748B'
  return '#22C55E'
}

export function MapView({ data, routes, stations, height = 520, layers = {} }: {
  data: MapData | null
  routes: any[]
  stations: any[]
  height?: number | string
  layers?: Partial<Record<'routes' | 'stations' | 'alerts' | 'risk' | 'lastKnown' | 'checkpoints', boolean>>
}) {
  const show = { routes: true, stations: true, alerts: true, risk: true, lastKnown: true, checkpoints: true, ...layers }
  const stById = Object.fromEntries(stations.map((s) => [s.id, s]))
  return (
    <MapContainer center={[22.5, 79.5]} zoom={5} style={{ height, width: '100%', borderRadius: 12 }} scrollWheelZoom>
      <TileLayer attribution='&copy; OpenStreetMap contributors' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
      {show.routes && routes.map((r) => (
        <Polyline key={r.id} positions={r.stops.map((s: any) => [s.lat, s.lon])} pathOptions={{ color: '#2563EB', weight: 4, opacity: .55, dashArray: '1 0' }}>
          <Tooltip sticky>{r.name} ({r.distance_km} km, straight-line approximation)</Tooltip>
        </Polyline>
      ))}
      {show.risk && data?.risk.map((r) => {
        const s = stById[r.station_id]
        if (!s) return null
        return (
          <CircleMarker key={`risk-${r.station_id}`} center={[s.lat, s.lon]} radius={14 + Math.min(r.count, 30)}
            pathOptions={{ color: '#EF4444', weight: 1, fillColor: '#EF4444', fillOpacity: .12 }}>
            <Tooltip>High-risk zone: {r.count} tamper events within 90 days near {s.name}</Tooltip>
          </CircleMarker>
        )
      })}
      {show.stations && stations.map((s) => (
        <CircleMarker key={s.id} center={[s.lat, s.lon]} radius={s.is_checkpoint && show.checkpoints ? 7 : 5}
          pathOptions={{ color: s.is_checkpoint && show.checkpoints ? '#14B8A6' : '#94A3B8', weight: 2, fillColor: '#0B1220', fillOpacity: 1 }}>
          <Tooltip>{s.name} ({s.code}){s.is_checkpoint ? ' · RFID checkpoint' : ''}</Tooltip>
        </CircleMarker>
      ))}
      {show.lastKnown && data?.last_known.map((d) => (
        <CircleMarker key={d.device_uid} center={[d.lat, d.lon]} radius={5} pathOptions={{ color: '#64748B', dashArray: '3 3', fillOpacity: .3 }}>
          <Tooltip>{d.device_uid} offline · last known position {dt(d.at)}</Tooltip>
        </CircleMarker>
      ))}
      {show.alerts && data?.alerts.map((a) => (
        <CircleMarker key={a.id} center={[a.lat, a.lon]} radius={a.status === 'OPEN' ? 8 : 4}
          pathOptions={{ color: SEVERITY[a.severity], fillColor: SEVERITY[a.severity], fillOpacity: a.status === 'OPEN' ? .9 : .35, weight: a.status === 'OPEN' ? 3 : 1 }}>
          <Popup>
            <strong>{a.title}</strong><br />
            {a.code} · {humanize(a.severity)} · {humanize(a.status)}<br />
            {dt(a.created_at)}<br />
            Location: {humanize(a.source)}{a.accuracy_m ? ` (±${Math.round(a.accuracy_m)} m)` : ''}
            {a.simulated ? <><br /><em>Simulated data</em></> : null}
          </Popup>
        </CircleMarker>
      ))}
      {data?.trains.filter((t) => t.lat != null).map((t) => (
        <Marker key={t.id} position={[t.lat, t.lon]} icon={trainIcon(trainColor(t), t.number)}>
          <Popup>
            <strong>{t.number}</strong> {t.name}<br />
            {humanize(t.status)} · {t.speed_kmh} km/h · km {t.progress_km}<br />
            Position: {humanize(t.position_source)} {t.position_at ? `at ${dt(t.position_at)}` : ''}<br />
            <Link to={`/app/trains/${t.id}`}>Open train</Link>
          </Popup>
        </Marker>
      ))}
    </MapContainer>
  )
}
