/**
 * RPF officer application (installable PWA, phone-first).
 * - NFC: Web NFC (Chrome on Android) reads the tag; on other devices the
 *   "Simulated NFC tap" button fetches a SUN message from the virtual seal.
 * - QR: BarcodeDetector on supported browsers, otherwise type the printed serial.
 *   QR identifies a seal; it does not authenticate it.
 * - Offline: verifications are queued on the phone and synchronised with an
 *   idempotency key when the connection returns.
 */
import { Camera, Check, CloudOff, LogOut, MapPin, Nfc, QrCode, RefreshCw, ScanLine, Siren, Wrench } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Logo, useTheme } from '../components/Layout'
import { Button, ErrorNote, Field, Input, Select, SeverityBadge, StatusBadge, useFetch } from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { ago, coord, humanize } from '../lib/format'
import { useLiveRefresh } from '../lib/live'

type Queued = { client_ref: string; body: any; at: string }
const QKEY = 'rr_officer_queue'
const loadQ = (): Queued[] => JSON.parse(localStorage.getItem(QKEY) ?? '[]')
const saveQ = (q: Queued[]) => localStorage.setItem(QKEY, JSON.stringify(q))

function useGps() {
  const [pos, setPos] = useState<{ lat: number; lon: number; acc: number } | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const capture = useCallback(() => {
    if (!navigator.geolocation) return setErr('This device has no location service')
    navigator.geolocation.getCurrentPosition(
      (p) => { setPos({ lat: p.coords.latitude, lon: p.coords.longitude, acc: p.coords.accuracy }); setErr(null) },
      (e) => setErr(`Location unavailable: ${e.message}`), { enableHighAccuracy: true, timeout: 10000 })
  }, [])
  return { pos, err, capture }
}

export default function Officer() {
  useTheme()
  const { user, logout, can } = useAuth()
  const [tab, setTab] = useState<'verify' | 'alerts' | 'seal' | 'queue'>('verify')
  const [queue, setQueue] = useState<Queued[]>(loadQ)
  const [online, setOnline] = useState(navigator.onLine)
  const [syncMsg, setSyncMsg] = useState<string | null>(null)

  const flush = useCallback(async () => {
    const q = loadQ()
    if (!q.length) return
    let done = 0
    const left: Queued[] = []
    for (const item of q) {
      try { await api('/api/mobile/verify', { body: { ...item.body, client_ref: item.client_ref } }); done++ } catch { left.push(item) }
    }
    saveQ(left)
    setQueue(left)
    setSyncMsg(`Synchronised ${done} queued verification${done === 1 ? '' : 's'}${left.length ? `, ${left.length} still waiting` : ''}`)
  }, [])
  useEffect(() => {
    const on = () => { setOnline(true); flush() }
    const off = () => setOnline(false)
    window.addEventListener('online', on)
    window.addEventListener('offline', off)
    if (navigator.onLine) flush()
    return () => { window.removeEventListener('online', on); window.removeEventListener('offline', off) }
  }, [flush])
  const enqueue = (body: any) => {
    const q = [...loadQ(), { client_ref: crypto.randomUUID(), body, at: new Date().toISOString() }]
    saveQ(q)
    setQueue(q)
  }
  return (
    <div className="mx-auto flex min-h-full max-w-[520px] flex-col">
      <header className="flex items-center justify-between bg-navy px-4 py-3 text-white">
        <Logo />
        <div className="flex items-center gap-2 text-right text-xs">
          <div><div className="font-semibold">{user?.full_name}</div><div className="opacity-70">{user?.role_label}</div></div>
          <button onClick={logout} aria-label="Sign out" className="rounded p-1.5 hover:bg-white/10"><LogOut size={18} /></button>
        </div>
      </header>
      {!online ? <div role="status" className="flex items-center gap-2 bg-amber/20 px-4 py-2 text-sm font-medium"><CloudOff size={16} /> Offline. Verifications are saved on this phone and sent when you reconnect.</div> : null}
      {syncMsg ? <div role="status" className="bg-ok/15 px-4 py-2 text-sm">{syncMsg}</div> : null}
      <main className="flex-1 p-4">
        {tab === 'verify' ? <Verify online={online} enqueue={enqueue} /> : null}
        {tab === 'alerts' ? <OfficerAlerts /> : null}
        {tab === 'seal' ? (can('seals.install') ? <SealWork /> : <p className="ink-2">Your role cannot install or remove seals.</p>) : null}
        {tab === 'queue' ? (
          <div className="space-y-3">
            <h1 className="text-2xl font-bold">Waiting to sync</h1>
            {queue.length === 0 ? <p className="ink-2">Nothing waiting. Every verification has reached the server.</p> : (
              <ul className="space-y-2">{queue.map((q) => <li key={q.client_ref} className="surface rounded-lg p-3 text-sm">Wagon {q.body.wagon_number}: {humanize(q.body.observed)} <span className="ink-3">saved {ago(q.at)}</span></li>)}</ul>
            )}
            <Button onClick={flush} disabled={!online || !queue.length}><RefreshCw size={16} /> Sync now</Button>
          </div>
        ) : null}
      </main>
      <nav className="surface sticky bottom-0 grid grid-cols-4 border-x-0 border-b-0 text-xs" aria-label="Officer app">
        {([['verify', 'Verify', ScanLine], ['alerts', 'Alerts', Siren], ['seal', 'Seals', Wrench], ['queue', `Queue (${queue.length})`, CloudOff]] as const).map(([k, label, Icon]) => (
          <button key={k} onClick={() => setTab(k)} aria-current={tab === k ? 'page' : undefined}
            className={`flex flex-col items-center gap-0.5 py-2.5 font-medium ${tab === k ? 'text-electric' : 'ink-3'}`}><Icon size={20} />{label}</button>
        ))}
      </nav>
    </div>
  )
}

function Scanner({ onCode, onTag }: { onCode: (code: string) => void; onTag?: (t: { seal_uid: string }) => void }) {
  const [manual, setManual] = useState('')
  const [msg, setMsg] = useState<string | null>(null)
  const video = useRef<HTMLVideoElement>(null)
  const [scanning, setScanning] = useState(false)
  const nfc = 'NDEFReader' in window
  const qr = 'BarcodeDetector' in window
  const readNfc = async () => {
    try {
      const r = new (window as any).NDEFReader()
      await r.scan()
      setMsg('Hold the phone against the seal tag')
      r.onreading = (ev: any) => {
        const uid = String(ev.serialNumber).replace(/:/g, '').toUpperCase()
        setMsg(`Tag read: ${uid}`)
        onTag?.({ seal_uid: uid })
        onCode(uid)
      }
    } catch (e: any) { setMsg(`NFC unavailable: ${e.message}`) }
  }
  const readQr = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } })
      setScanning(true)
      const v = video.current!
      v.srcObject = stream
      await v.play()
      const det = new (window as any).BarcodeDetector({ formats: ['qr_code'] })
      const tick = async () => {
        const codes = await det.detect(v).catch(() => [])
        if (codes.length) {
          stream.getTracks().forEach((t) => t.stop())
          setScanning(false)
          onCode(codes[0].rawValue)
        } else if (v.srcObject) requestAnimationFrame(tick)
      }
      tick()
    } catch (e: any) { setMsg(`Camera unavailable: ${e.message}`) }
  }
  return (
    <div className="space-y-2">
      <div className="grid grid-cols-2 gap-2">
        <Button variant="outline" onClick={readNfc} disabled={!nfc} title={nfc ? '' : 'Web NFC needs Chrome on Android'}><Nfc size={18} /> Tap NFC tag</Button>
        <Button variant="outline" onClick={readQr} disabled={!qr} title={qr ? '' : 'QR scanning is not supported in this browser'}><QrCode size={18} /> Scan QR label</Button>
      </div>
      {scanning ? <video ref={video} className="w-full rounded-lg" muted playsInline /> : <video ref={video} hidden muted playsInline />}
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (manual) onCode(manual.trim()) }}>
        <Input aria-label="Wagon number, seal serial or tag UID" placeholder="Type wagon no., seal serial or tag UID" value={manual} onChange={(e) => setManual(e.target.value)} />
        <Button type="submit">Find</Button>
      </form>
      {msg ? <p className="ink-3 text-sm">{msg}</p> : null}
      {!nfc ? <p className="ink-3 text-xs">This browser cannot read NFC. Find the wagon by number, then use the simulated tag tap.</p> : null}
    </div>
  )
}

function Verify({ online, enqueue }: { online: boolean; enqueue: (b: any) => void }) {
  const [wagon, setWagon] = useState<any>(null)
  const [read, setRead] = useState<any>(null)
  const [observed, setObserved] = useState('INTACT')
  const [note, setNote] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [result, setResult] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const gps = useGps()
  const find = async (code: string) => {
    setErr(null); setResult(null)
    try { const w = await api(`/api/mobile/lookup?code=${encodeURIComponent(code)}`); if (w.seal_only) setErr(`Seal ${w.seal_only.serial} is not installed on any wagon (${humanize(w.seal_only.status)})`); else setWagon(w); gps.capture() }
    catch (e: any) { setErr(e.message) }
  }
  const simTap = async () => {
    try { setRead(await api(`/api/sim/tag-tap/${wagon.id}`)) } catch (e: any) { setErr(e.message) }
  }
  const submit = async () => {
    const body = { wagon_number: wagon.number, observed, read, note, lat: gps.pos?.lat ?? null, lon: gps.pos?.lon ?? null }
    if (!online) { enqueue(body); setResult({ result: 'QUEUED' }); return }
    setBusy(true)
    try { setResult(await api('/api/mobile/verify', { body })) } catch (e: any) {
      if (e.status === undefined || e.status >= 500) { enqueue(body); setResult({ result: 'QUEUED' }) } else setErr(e.message)
    } finally { setBusy(false) }
  }
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">Verify a wagon seal</h1>
      <Scanner onCode={find} onTag={(t) => setRead({ ...t, ctr: null })} />
      <ErrorNote error={err} />
      {wagon ? (
        <div className="surface space-y-3 rounded-xl p-4">
          <div className="flex items-start justify-between gap-2">
            <div><div className="font-display text-xl font-bold">Wagon {wagon.number}</div>
              <div className="ink-3 text-sm">{wagon.train_number} · position {wagon.position} · {wagon.cargo}</div>
              <div className="text-sm">Seal {wagon.seal?.serial ?? 'none'} {wagon.seal ? <span className="ink-3">UID {wagon.seal.seal_uid}</span> : null}</div></div>
            <StatusBadge code={wagon.status.code} />
          </div>
          <div className="text-sm">
            {read?.cmac ? <span className="text-ok">Authenticated tag message read (counter {read.ctr}{read.simulated ? ', simulated tap' : ''})</span>
              : read ? <span className="text-amber">Tag UID read without an authentication code. Identity only.</span>
              : <Button size="sm" variant="outline" onClick={simTap}><Nfc size={14} /> Simulated NFC tap</Button>}
          </div>
          <Field label="What do you see?">
            <Select value={observed} onChange={(e) => setObserved(e.target.value)}>
              <option value="INTACT">Seal present and intact</option><option value="DAMAGED">Seal present but damaged</option><option value="ABSENT">No seal on the wagon</option>
            </Select>
          </Field>
          <Field label="Note (optional)"><Input value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          <div className="ink-3 flex items-center gap-1 text-xs"><MapPin size={13} />
            {gps.pos ? `${coord(gps.pos.lat, gps.pos.lon)} ±${Math.round(gps.pos.acc)} m` : gps.err ?? 'Capturing location…'}
            <button className="ml-1 text-electric underline" onClick={gps.capture}>Retry</button></div>
          <Button className="w-full" busy={busy} onClick={submit}><Check size={16} /> {online ? 'Submit verification' : 'Save verification for sync'}</Button>
          {result ? (
            <div role="status" className={`rounded-lg p-3 text-sm font-semibold ${result.alert ? 'bg-red-500/15 text-danger' : result.result === 'QUEUED' ? 'bg-amber/15' : 'bg-ok/15 text-ok'}`}>
              {result.result === 'QUEUED' ? 'Saved on this phone. It will be sent when you are back online.' : `${humanize(result.result)}${result.alert ? `: alert ${result.alert} raised` : ''}`}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

function OfficerAlerts() {
  const { user } = useAuth()
  const alerts = useFetch<any[]>('/api/alerts?status=OPEN,ACKNOWLEDGED')
  useLiveRefresh(['alert', 'alert_update'], alerts.reload, 300)
  const [photoFor, setPhotoFor] = useState<any>(null)
  const gps = useGps()
  const [msg, setMsg] = useState<string | null>(null)
  const mine = (alerts.data ?? []).filter((a) => a.assigned_officer?.username === user?.username)
  const others = (alerts.data ?? []).filter((a) => a.assigned_officer?.username !== user?.username)
  const card = (a: any) => (
    <li key={a.id} className="surface rounded-xl p-3">
      <div className="flex items-center gap-2"><SeverityBadge s={a.severity} /><span className="ink-3 text-xs">{ago(a.created_at)}</span></div>
      <div className="mt-1 font-semibold">{a.title}</div>
      <div className="ink-3 text-xs">{a.train_number} · wagon {a.wagon_number ?? '—'} · {a.nearest_station?.name ?? ''}</div>
      <div className="ink-2 mt-1 text-sm">{a.recommended_response}</div>
      <div className="mt-2 flex flex-wrap gap-2">
        {a.lat != null ? <a className="text-sm text-electric underline" href={`https://www.openstreetmap.org/?mlat=${a.lat}&mlon=${a.lon}#map=15/${a.lat}/${a.lon}`} target="_blank" rel="noreferrer">Open location</a> : null}
        {a.status === 'OPEN' ? <Button size="sm" onClick={async () => { await api(`/api/alerts/${a.id}/ack`, { method: 'POST' }); alerts.reload() }}>Acknowledge</Button> : null}
        {a.incident ? <Button size="sm" variant="outline" onClick={() => { setPhotoFor(a); gps.capture() }}><Camera size={14} /> Add photo evidence</Button> : null}
      </div>
    </li>
  )
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">Alerts</h1>
      {msg ? <p role="status" className="text-sm text-ok">{msg}</p> : null}
      <h2 className="text-lg font-semibold">Assigned to you ({mine.length})</h2>
      {mine.length ? <ul className="space-y-2">{mine.map(card)}</ul> : <p className="ink-3 text-sm">Nothing assigned to you.</p>}
      <h2 className="text-lg font-semibold">Other open alerts ({others.length})</h2>
      <ul className="space-y-2">{others.slice(0, 10).map(card)}</ul>
      {photoFor ? (
        <form className="surface fixed inset-x-0 bottom-0 z-50 mx-auto max-w-[520px] space-y-3 rounded-t-2xl p-4 shadow-2xl" onSubmit={async (e) => {
          e.preventDefault()
          const f = (e.currentTarget.elements.namedItem('photo') as HTMLInputElement).files?.[0]
          if (!f) return
          const fd = new FormData(); fd.append('file', f); fd.append('note', `Field photo by ${user?.full_name}`)
          if (gps.pos) { fd.append('lat', String(gps.pos.lat)); fd.append('lon', String(gps.pos.lon)) }
          await api(`/api/incidents/${photoFor.incident.id}/evidence`, { form: fd })
          setMsg(`Photo added to ${photoFor.incident.code}`); setPhotoFor(null)
        }}>
          <div className="font-semibold">Evidence for {photoFor.incident.code}</div>
          <input name="photo" type="file" accept="image/*" capture="environment" required />
          <div className="ink-3 text-xs">{gps.pos ? `Location ${coord(gps.pos.lat, gps.pos.lon)}` : gps.err ?? 'Capturing location…'}</div>
          <div className="flex gap-2"><Button type="submit">Upload photo</Button><Button type="button" variant="outline" onClick={() => setPhotoFor(null)}>Cancel</Button></div>
        </form>
      ) : null}
    </div>
  )
}

function SealWork() {
  const [seal, setSeal] = useState<any>(null)
  const [wagonNo, setWagonNo] = useState('')
  const [code, setCode] = useState('')
  const [reason, setReason] = useState('Destination de-sealing')
  const [err, setErr] = useState<string | null>(null)
  const [msg, setMsg] = useState<string | null>(null)
  const find = async (c: string) => {
    setErr(null); setMsg(null)
    try {
      const r = await api(`/api/mobile/lookup?code=${encodeURIComponent(c)}`)
      const list = await api<any[]>(`/api/seals?q=${encodeURIComponent(r.seal_only?.serial ?? r.seal?.serial ?? c)}`)
      setSeal(list[0] ?? null)
    } catch (e: any) { setErr(e.message) }
  }
  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setErr(null)
    try { await fn(); setMsg(ok); setSeal(null) } catch (e: any) { setErr(e.message) }
  }
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">Install or remove a seal</h1>
      <p className="ink-3 text-sm">Scan the seal's QR label or tag, or type its serial.</p>
      <Scanner onCode={find} />
      <ErrorNote error={err} />
      {msg ? <p role="status" className="text-sm font-semibold text-ok">{msg}</p> : null}
      {seal ? (
        <div className="surface space-y-3 rounded-xl p-4">
          <div className="font-display text-xl font-bold">{seal.serial}</div>
          <div className="ink-3 text-sm">{humanize(seal.status)} · {seal.wagon ? `on wagon ${seal.wagon.number}` : 'not installed'}</div>
          {seal.status === 'AVAILABLE' ? (
            <>
              <Field label="Wagon number"><Input value={wagonNo} onChange={(e) => setWagonNo(e.target.value)} /></Field>
              <Button onClick={() => run(async () => {
                const w = await api(`/api/mobile/lookup?code=${encodeURIComponent(wagonNo)}`)
                await api(`/api/seals/${seal.id}/assign`, { body: { wagon_id: w.id } })
              }, 'Seal installed. Installation record signed and stored.')}>Install seal on wagon</Button>
            </>
          ) : seal.wagon ? (
            <>
              <Field label="Approved authorization code"><Input value={code} onChange={(e) => setCode(e.target.value)} placeholder="AUTH-2026-000001" /></Field>
              <Field label="Reason"><Input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
              <Button variant="danger" onClick={() => run(() => api(`/api/seals/${seal.id}/remove`, { body: { reason, authorization_code: code || null } }), 'Seal removed and sent for inspection.')}>Remove seal</Button>
            </>
          ) : <p className="ink-2 text-sm">This seal is not available for installation.</p>}
        </div>
      ) : null}
    </div>
  )
}
