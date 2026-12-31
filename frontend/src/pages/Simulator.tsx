import {
  Battery, Cable, CheckCircle2, CircleStop, DoorOpen, Hammer, KeyRound, Nfc, Play, Power, RefreshCw, Replace,
  RotateCcw, SatelliteDish, ShieldCheck, Waves, Wifi, WifiOff, Wrench,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { TrainRake } from '../components/TrainRake'
import { Button, ErrorNote, Loading, PageHeader, Panel, Select, useFetch } from '../components/ui'
import { WagonPanel } from '../components/WagonPanel'
import { api } from '../lib/api'
import { dt } from '../lib/format'
import { useLiveRefresh } from '../lib/live'

type Act = { id: string; label: string; Icon: typeof Play; wagon?: boolean; tone?: 'danger' | 'primary' | 'outline'; params?: object }

const GROUPS: { title: string; hint: string; actions: Act[] }[] = [
  { title: 'Journey', hint: 'Run these in order for a normal journey.', actions: [
    { id: 'install_seal', label: 'Install seal', Icon: Wrench, tone: 'primary' },
    { id: 'activate', label: 'Activate seal', Icon: ShieldCheck, tone: 'primary' },
    { id: 'start_journey', label: 'Start journey', Icon: Play, tone: 'primary' },
    { id: 'normal_movement', label: 'Simulate normal movement', Icon: Waves },
    { id: 'checkpoint_scan', label: 'Pass RFID checkpoint', Icon: Nfc },
    { id: 'complete_journey', label: 'Complete journey', Icon: CheckCircle2 },
  ] },
  { title: 'Attacks on the selected wagon', hint: 'Select a wagon in the rake first.', actions: [
    { id: 'tamper', label: 'Simulate tampering (cut cable)', Icon: Cable, wagon: true, tone: 'danger' },
    { id: 'unauthorized_open', label: 'Simulate unauthorized opening', Icon: DoorOpen, wagon: true, tone: 'danger' },
    { id: 'seal_removal', label: 'Simulate seal removal', Icon: Hammer, wagon: true, tone: 'danger' },
    { id: 'seal_replacement', label: 'Simulate seal replacement', Icon: Replace, wagon: true, tone: 'danger' },
    { id: 'suspicious_stop', label: 'Halt and handle door', Icon: CircleStop, wagon: true },
    { id: 'resume', label: 'Resume running', Icon: Play },
  ] },
  { title: 'Conditions and faults', hint: 'Network, GNSS, power and restarts.', actions: [
    { id: 'low_battery', label: 'Simulate low battery', Icon: Battery, wagon: true },
    { id: 'disconnect_internet', label: 'Disconnect internet', Icon: WifiOff },
    { id: 'restore_internet', label: 'Restore internet', Icon: Wifi },
    { id: 'gps_off', label: 'Simulate GPS unavailability', Icon: SatelliteDish },
    { id: 'gps_on', label: 'Restore GPS', Icon: SatelliteDish },
    { id: 'device_restart', label: 'Restart seal device', Icon: Power, wagon: true },
    { id: 'resend_last', label: 'Replay last 5 messages', Icon: RefreshCw },
  ] },
  { title: 'Authorized access', hint: 'Allowed only inside a station geofence.', actions: [
    { id: 'authorized_unlock', label: 'Authorized unlock', Icon: KeyRound, wagon: true, tone: 'primary' },
    { id: 'close_door', label: 'Close door and re-seal', Icon: DoorOpen, wagon: true },
    { id: 'reset_train', label: 'Reset train to origin', Icon: RotateCcw },
  ] },
]

export default function Simulator() {
  const trains = useFetch<any[]>('/api/trains')
  const [tid, setTid] = useState<number | null>(null)
  useEffect(() => { if (!tid && trains.data?.length) setTid(trains.data[0].id) }, [trains.data, tid])
  const train = useFetch<any>(tid ? `/api/trains/${tid}` : null, [tid])
  const sim = useFetch<any>(tid ? `/api/sim/${tid}` : null, [tid])
  const [sel, setSel] = useState<number | null>(null)
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [last, setLast] = useState<any>(null)
  useLiveRefresh(['train', 'wagon', 'alert', 'checkpoint', 'sync', 'guard_local', 'sim_log'], () => { train.reload(); sim.reload() }, 500)
  useEffect(() => setSel(null), [tid])
  const run = async (a: Act) => {
    if (a.wagon && !sel) return setErr('Select a wagon in the rake first.')
    setErr(null)
    setBusy(a.id)
    try {
      const r = await api(`/api/sim/${tid}/action`, { body: { action: a.id, wagon_id: a.wagon ? sel : null, params: a.params ?? {} } })
      setLast({ action: a.label, result: r.result })
      sim.setData(r.state)
      train.reload()
    } catch (e: any) {
      setErr(e.message)
    } finally {
      setBusy('')
    }
  }
  const s = sim.data
  const tr = train.data
  return (
    <div className="space-y-5">
      <PageHeader title="IoT simulator" sub="Virtual seals and gateways produce signed messages. They go through the same ingestion pipeline, database, alerting and map as real hardware. Everything made here is labelled Simulated." />
      <div className="flex flex-wrap items-center gap-3">
        <Select aria-label="Train" className="max-w-[300px]" value={tid ?? ''} onChange={(e) => setTid(Number(e.target.value))}>
          {trains.data?.map((t) => <option key={t.id} value={t.id}>{t.number}: {t.name}</option>)}
        </Select>
        {s ? (
          <div className="flex flex-wrap gap-2 text-sm">
            <Chip ok={s.running} label={s.running ? `Running ${s.speed_kmh} km/h` : 'Not running'} />
            <Chip ok={s.internet} label={s.internet ? 'Cellular up' : 'Cellular down'} />
            <Chip ok={s.gps_ok} label={s.gps_ok ? 'GNSS fix' : 'No GNSS'} />
            <Chip ok={s.flash.pending === 0} label={`Flash: ${s.flash.stored} stored, ${s.flash.pending} awaiting sync`} />
            <label className="ink-2 flex items-center gap-2">Time scale
              <Select className="!w-auto !py-1" value={s.time_scale} onChange={async (e) => { await api(`/api/sim/${tid}/action`, { body: { action: 'set_time_scale', params: { value: Number(e.target.value) } } }); sim.reload() }}>
                {[30, 90, 180, 360].map((v) => <option key={v} value={v}>{v}×</option>)}
              </Select>
            </label>
          </div>
        ) : null}
      </div>
      <ErrorNote error={err} />
      {!tr ? <Loading /> : (
        <Panel title={`${tr.number}, km ${tr.progress_km} of ${tr.route?.distance_km}${tr.next_station ? `, next ${tr.next_station.name}` : ''}`}>
          <TrainRake wagons={tr.wagons} selected={sel} onSelect={setSel} gatewayOnline={tr.gateway?.online} number={tr.number} />
          <p className="ink-3 mt-1 text-sm">{sel ? `Selected wagon ${tr.wagons.find((w: any) => w.id === sel)?.position}. Wagon actions apply to it.` : 'Select a wagon to target wagon actions. Without a selection, journey actions apply to the whole rake.'}</p>
        </Panel>
      )}
      <div className="grid gap-5 xl:grid-cols-[1fr_420px]">
        <div className="grid gap-5 md:grid-cols-2">
          {GROUPS.map((g) => (
            <Panel key={g.title} title={g.title}>
              <p className="ink-3 mb-2 text-sm">{g.hint}</p>
              <div className="flex flex-wrap gap-2">
                {g.actions.map((a) => (
                  <Button key={a.id} variant={a.tone ?? 'outline'} busy={busy === a.id} disabled={!!busy || (a.wagon && !sel)} onClick={() => run(a)} size="sm">
                    <a.Icon size={15} aria-hidden /> {a.label}
                  </Button>
                ))}
              </div>
            </Panel>
          ))}
          <Panel title="Last result" className="md:col-span-2">
            {last ? (
              <div className="text-sm"><strong>{last.action}</strong>
                <pre className="surface-2 mt-2 max-h-[220px] overflow-auto rounded p-2 text-xs">{JSON.stringify(last.result, null, 2)}</pre>
              </div>
            ) : <p className="ink-3 text-sm">Run an action to see what the pipeline returned: classification, alert ID, sync counts or checkpoint results.</p>}
          </Panel>
        </div>
        <div className="space-y-5">
          <Panel title="Guard unit (local alarms during outages)">
            {s?.guard_alerts.length ? (
              <ul className="space-y-1.5 text-sm">{s.guard_alerts.map((g: any, i: number) => (
                <li key={i} className="rounded border border-red-500/40 bg-red-500/10 px-2 py-1"><span className="font-semibold text-danger">{g.type.replace(/_/g, ' ')}</span> <span className="ink-3">{dt(g.ts)}</span><div className="text-xs">{g.text}</div></li>
              ))}</ul>
            ) : <p className="ink-3 text-sm">No local alarms. Disconnect the internet, then tamper with a wagon: the Guard is alarmed here while the control room cannot see the event until sync.</p>}
          </Panel>
          {sel ? <Panel title="Selected wagon"><WagonPanel wagonId={sel} /></Panel> : null}
          <Panel title="Device log" pad={false}>
            <ul className="max-h-[420px] divide-y divide-[var(--line)] overflow-y-auto text-[13px]">
              {s?.log.map((l: any, i: number) => (
                <li key={i} className={`px-3 py-1.5 ${l.level === 'alert' ? 'text-danger' : l.level === 'warn' ? 'text-amber' : ''}`}><span className="ink-3">{dt(l.ts)}</span> {l.text}</li>
              ))}
            </ul>
          </Panel>
        </div>
      </div>
    </div>
  )
}

function Chip({ ok, label }: { ok: boolean; label: string }) {
  return <span className={`rounded-md px-2 py-1 font-medium ${ok ? 'bg-ok/15 text-ok' : 'bg-amber/15 text-amber'}`}>{label}</span>
}
