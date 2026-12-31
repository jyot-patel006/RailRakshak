import { useState } from 'react'
import { MapView } from '../components/MapView'
import { PageHeader, Panel, Select, SEVERITY, useFetch } from '../components/ui'
import { humanize } from '../lib/format'
import { useLiveRefresh } from '../lib/live'

const TYPES = ['SEAL_CABLE_CUT', 'UNAUTHORIZED_OPENING', 'UNAUTHORIZED_OPENING_OUTSIDE_STATION', 'FORCED_REMOVAL', 'ENCLOSURE_TAMPER',
  'SEAL_REPLACED', 'SEAL_AUTH_FAILURE', 'SEAL_MISSING', 'SUSPICIOUS_ACTIVITY', 'UNUSUAL_STOPPAGE', 'SEAL_NOT_VERIFIED', 'LOW_BATTERY']

export default function LiveMap() {
  const [f, setF] = useState({ train_id: '', station_id: '', days: '30', incident_type: '' })
  const [layers, setLayers] = useState({ routes: true, stations: true, alerts: true, risk: true, lastKnown: true, checkpoints: true })
  const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v) as [string, string][])
  const map = useFetch<any>(`/api/map?${qs}`, [qs.toString()])
  const trains = useFetch<any[]>('/api/trains')
  const routes = useFetch<any[]>('/api/routes')
  const stations = useFetch<any[]>('/api/stations')
  useLiveRefresh(['train', 'alert', 'alert_update'], map.reload, 1200)
  return (
    <div className="space-y-4">
      <PageHeader title="Security map" sub="Trains, routes, checkpoints, incident locations and high-risk zones. Every marker shows where its position came from." />
      <Panel>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          <Select aria-label="Train" value={f.train_id} onChange={(e) => setF({ ...f, train_id: e.target.value })}>
            <option value="">All trains</option>{trains.data?.map((t) => <option key={t.id} value={t.id}>{t.number}</option>)}
          </Select>
          <Select aria-label="Station" value={f.station_id} onChange={(e) => setF({ ...f, station_id: e.target.value })}>
            <option value="">All stations</option>{stations.data?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
          <Select aria-label="Date range" value={f.days} onChange={(e) => setF({ ...f, days: e.target.value })}>
            <option value="1">Last 24 hours</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="90">Last 90 days</option>
          </Select>
          <Select aria-label="Incident type" value={f.incident_type} onChange={(e) => setF({ ...f, incident_type: e.target.value })}>
            <option value="">All incident types</option>{TYPES.map((t) => <option key={t} value={t}>{humanize(t)}</option>)}
          </Select>
        </div>
        <fieldset className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm">
          <legend className="sr-only">Map layers</legend>
          {Object.entries({ routes: 'Routes', stations: 'Stations', checkpoints: 'RFID checkpoints', alerts: 'Incidents', risk: 'High-risk zones', lastKnown: 'Last-known device positions' }).map(([k, label]) => (
            <label key={k} className="flex items-center gap-1.5">
              <input type="checkbox" checked={(layers as any)[k]} onChange={(e) => setLayers({ ...layers, [k]: e.target.checked })} /> {label}
            </label>
          ))}
        </fieldset>
      </Panel>
      <MapView data={map.data} routes={routes.data ?? []} stations={stations.data ?? []} height="calc(100vh - 330px)" layers={layers} />
      <div className="ink-2 flex flex-wrap gap-4 text-[13px]">
        {Object.entries(SEVERITY).map(([k, c]) => <span key={k} className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-full" style={{ background: c }} />{humanize(k)}</span>)}
        <span>Filled markers are open alerts. Route lines are straight-line approximations between stations.</span>
        <span>{map.data?.alerts.length ?? 0} incidents shown</span>
      </div>
    </div>
  )
}
