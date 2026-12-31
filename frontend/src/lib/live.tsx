import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { getToken } from './api'

export type LiveMsg = { kind: string; ts: string; data: any }
type Listener = (m: LiveMsg) => void
export type Toast = { id: number; title: string; body: string; severity: string; href?: string }

type Ctx = {
  connected: boolean
  subscribe: (fn: Listener) => () => void
  toasts: Toast[]
  dismiss: (id: number) => void
  sound: boolean
  setSound: (v: boolean) => void
  unread: number
  clearUnread: () => void
}

const LiveCtx = createContext<Ctx>(null as unknown as Ctx)

/** Short two-tone alarm generated in the browser (no audio files). */
function alarm(severity: string) {
  try {
    const ctx = new AudioContext()
    const tones = severity === 'CRITICAL' ? [880, 660, 880, 660] : [740, 520]
    tones.forEach((f, i) => {
      const o = ctx.createOscillator()
      const g = ctx.createGain()
      o.frequency.value = f
      o.type = 'square'
      g.gain.value = 0.05
      o.connect(g).connect(ctx.destination)
      o.start(ctx.currentTime + i * 0.18)
      o.stop(ctx.currentTime + i * 0.18 + 0.15)
    })
    setTimeout(() => ctx.close(), 1500)
  } catch {
    /* audio unavailable */
  }
}

export function LiveProvider({ children }: { children: ReactNode }) {
  const [connected, setConnected] = useState(false)
  const [toasts, setToasts] = useState<Toast[]>([])
  const [sound, setSoundState] = useState(() => localStorage.getItem('rr_sound') !== '0')
  const [unread, setUnread] = useState(0)
  const listeners = useRef(new Set<Listener>())
  const soundRef = useRef(sound)
  soundRef.current = sound

  const setSound = (v: boolean) => {
    localStorage.setItem('rr_sound', v ? '1' : '0')
    setSoundState(v)
  }

  useEffect(() => {
    let ws: WebSocket | null = null
    let stop = false
    let ping: number | undefined
    let retry: number | undefined
    const connect = () => {
      const tok = getToken()
      if (!tok || stop) return
      const proto = location.protocol === 'https:' ? 'wss' : 'ws'
      ws = new WebSocket(`${proto}://${location.host}/ws?token=${encodeURIComponent(tok)}`)
      ws.onopen = () => {
        setConnected(true)
        ping = window.setInterval(() => ws?.readyState === 1 && ws.send('ping'), 25000)
      }
      ws.onclose = () => {
        setConnected(false)
        clearInterval(ping)
        if (!stop) retry = window.setTimeout(connect, 3000)
      }
      ws.onmessage = (ev) => {
        const msg: LiveMsg = JSON.parse(ev.data)
        listeners.current.forEach((fn) => fn(msg))
        if (msg.kind === 'alert') {
          const a = msg.data
          setUnread((n) => n + 1)
          const t: Toast = {
            id: Date.now() + Math.random(),
            title: a.title,
            body: `${a.train_number ?? ''} ${a.wagon_number ? '· wagon ' + a.wagon_number : ''} · ${a.code}`,
            severity: a.severity,
            href: a.incident ? `/app/incidents/${a.incident.id}` : '/app/alerts',
          }
          setToasts((ts) => [t, ...ts].slice(0, 5))
          setTimeout(() => setToasts((ts) => ts.filter((x) => x.id !== t.id)), a.severity === 'CRITICAL' ? 15000 : 8000)
          if (soundRef.current && (a.severity === 'CRITICAL' || a.severity === 'HIGH')) alarm(a.severity)
          if ('Notification' in window && Notification.permission === 'granted' && document.hidden) {
            new Notification(`RailRakshak ${a.severity}`, { body: a.title })
          }
        }
      }
    }
    connect()
    return () => {
      stop = true
      clearInterval(ping)
      clearTimeout(retry)
      ws?.close()
    }
  }, [])

  const subscribe = useCallback((fn: Listener) => {
    listeners.current.add(fn)
    return () => {
      listeners.current.delete(fn)
    }
  }, [])
  const dismiss = (id: number) => setToasts((ts) => ts.filter((t) => t.id !== id))
  return (
    <LiveCtx.Provider value={{ connected, subscribe, toasts, dismiss, sound, setSound, unread, clearUnread: () => setUnread(0) }}>
      {children}
    </LiveCtx.Provider>
  )
}

export const useLive = () => useContext(LiveCtx)

/** Re-run `fn` whenever a live message of one of `kinds` arrives (debounced). */
export function useLiveRefresh(kinds: string[], fn: () => void, delay = 400) {
  const { subscribe } = useLive()
  const fnRef = useRef(fn)
  fnRef.current = fn
  const key = kinds.join(',')
  useEffect(() => {
    let t: number | undefined
    const ks = key.split(',')
    const un = subscribe((m) => {
      if (ks.includes(m.kind)) {
        clearTimeout(t)
        t = window.setTimeout(() => fnRef.current(), delay)
      }
    })
    return () => {
      clearTimeout(t)
      un()
    }
  }, [key, subscribe, delay])
}
