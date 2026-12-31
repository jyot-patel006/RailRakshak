import { RadioTower } from 'lucide-react'
import { STATUS } from './ui'
import { useT } from '../lib/i18n'

export type WagonLite = {
  id: number
  number: string
  position: number
  wagon_type: string
  cargo: string
  status: { code: string; label: string }
  seal: { serial: string } | null
  device: { battery_pct: number | null; online: boolean } | null
}

/**
 * The rake drawn as rolling stock on a track: locomotive with the train gateway,
 * then every wagon in marshalling order. Colour is never the only signal —
 * each car carries the status icon and its short label.
 */
export function TrainRake({ wagons, selected, onSelect, gatewayOnline, number }: {
  wagons: WagonLite[]
  selected?: number | null
  onSelect?: (id: number) => void
  gatewayOnline?: boolean
  number?: string
}) {
  const { t } = useT()
  return (
    <div className="overflow-x-auto pb-2" role="list" aria-label={`Rake of train ${number ?? ''}`}>
      <div className="relative inline-flex min-w-full items-end gap-[6px] px-1 pt-2 pb-4">
        {/* track */}
        <div aria-hidden className="absolute right-0 bottom-1.5 left-0 h-[3px] rounded" style={{ background: 'var(--track)' }} />
        <div aria-hidden className="absolute right-0 bottom-0 left-0 h-[6px]"
          style={{ backgroundImage: 'repeating-linear-gradient(90deg, var(--track) 0 3px, transparent 3px 14px)', opacity: .55 }} />
        {/* locomotive + gateway */}
        <div role="listitem" className="relative flex h-[92px] w-[86px] shrink-0 flex-col justify-between rounded-l-[22px] rounded-r-md px-2 py-1.5 text-white"
          style={{ background: '#102A43', border: '2px solid #2563EB' }}>
          <div className="flex items-center justify-between text-[11px] font-semibold opacity-80">
            <span>Loco</span>
            <RadioTower size={14} className={gatewayOnline ? 'text-teal' : 'text-slate-400'} aria-hidden />
          </div>
          <div className="text-[11px] leading-tight">
            Gateway<br />
            <span className={gatewayOnline ? 'text-teal' : 'text-slate-300'}>{gatewayOnline ? 'online' : 'offline'}</span>
          </div>
          <Wheels />
        </div>
        {wagons.map((w) => {
          const s = STATUS[w.status.code] ?? STATUS.UNSEALED
          const sel = selected === w.id
          const alarm = w.status.code === 'TAMPERED' || w.status.code === 'MISSING'
          return (
            <button key={w.id} role="listitem" onClick={() => onSelect?.(w.id)}
              aria-pressed={sel} aria-label={`Wagon ${w.position}, ${w.number}, ${t(s.label)}`}
              className={`relative flex h-[92px] w-[104px] shrink-0 flex-col justify-between rounded-md px-2 py-1.5 text-left transition-transform ${sel ? '-translate-y-1.5' : 'hover:-translate-y-0.5'} ${alarm ? 'rr-pulse' : ''}`}
              style={{ background: s.bg, border: `2px solid ${sel ? 'var(--ink)' : s.color}` }}>
              <span aria-hidden className="absolute top-0 right-0 left-0 h-[5px] rounded-t-[3px]" style={{ background: s.color }} />
              <span className="mt-1 flex items-center justify-between">
                <span className="text-[13px] font-bold">{w.position}</span>
                <s.Icon size={16} style={{ color: s.color }} aria-hidden />
              </span>
              <span className="text-[11px] leading-tight">
                <span className="block font-semibold" style={{ color: s.color }}>{t(s.label).split(' (')[0]}</span>
                <span className="ink-3 block">{w.wagon_type} ·{w.number.slice(-5)}</span>
              </span>
              <Wheels />
            </button>
          )
        })}
      </div>
    </div>
  )
}

function Wheels() {
  return (
    <span aria-hidden className="absolute -bottom-[7px] left-0 flex w-full justify-between px-2">
      {[0, 1, 2, 3].map((i) => (
        <span key={i} className={`h-[11px] w-[11px] rounded-full border-2 ${i === 1 ? 'mr-auto' : ''} ${i === 2 ? 'ml-auto' : ''}`}
          style={{ background: 'var(--surface)', borderColor: 'var(--ink-3)' }} />
      ))}
    </span>
  )
}

export function Legend() {
  const { t } = useT()
  const order = ['INTACT', 'TAMPERED', 'SUSPICIOUS', 'LOW_BATTERY', 'OFFLINE', 'MISSING', 'AUTHORIZED_OPEN']
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-[13px]">
      {order.map((k) => {
        const s = STATUS[k]
        return (
          <li key={k} className="flex items-center gap-1.5">
            <s.Icon size={14} style={{ color: s.color }} aria-hidden />
            <span className="ink-2">{t(s.label)}</span>
          </li>
        )
      })}
    </ul>
  )
}
